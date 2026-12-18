"""Lambda handlers of the AWS pipeline (orchestration/aws/handlers.py)."""

import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

HANDLERS = Path(__file__).resolve().parent.parent / "orchestration" / "aws" / "handlers.py"


@pytest.fixture(scope="module")
def handlers():
    # In the image handlers.py sits next to the packages; here it is loaded by path.
    spec = importlib.util.spec_from_file_location("handlers", HANDLERS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_scheduled_time_comes_from_the_scheduler(handlers):
    event = {"scheduled_time": "2026-12-09T15:25:00Z"}
    assert handlers.scheduled_time(event) == datetime(2026, 12, 9, 15, 25, tzinfo=UTC)
    assert handlers.scheduled_time({}) > datetime.now(UTC) - timedelta(minutes=1)


def test_ingest_covers_the_interval_ending_at_the_scheduled_time(handlers, monkeypatch):
    calls = []

    def fake_window(feed, settings, *, start, end):
        calls.append((feed.name, start, end))
        return {"loaded": 1}

    monkeypatch.setattr(handlers.core, "ingest_window", fake_window)

    handlers.ingest({"feed": "gkg", "scheduled_time": "2026-12-09T15:02:00Z"})

    end = datetime(2026, 12, 9, 15, 2, tzinfo=UTC)
    assert calls == [("gdelt_gkg", end - timedelta(minutes=15), end)]


def test_ingest_with_a_range_backfills_it(handlers, monkeypatch):
    seen = []

    def fake_slots(feed, slots, settings):
        seen.extend(slots)
        return []

    monkeypatch.setattr(handlers.core, "ingest_slots", fake_slots)

    summary = handlers.ingest({"feed": "events", "start": "2026-12-04", "end": "2026-12-04T01:00"})

    assert summary["failed"] == 0
    assert seen == [datetime(2026, 12, 4, 0, 15 * i, tzinfo=UTC) for i in range(4)]


class FakeLock:
    def __init__(self, free=True):
        self.free, self.released = free, False

    def acquire(self):
        return self.free

    def release(self):
        self.released = True


@pytest.fixture
def transform_env(handlers, monkeypatch):
    """Records dbt calls, maintenance and exports instead of reaching AWS."""
    import serving.athena

    calls = {"dbt": [], "maintained": 0, "exported": 0, "lock": FakeLock()}
    monkeypatch.setattr(handlers, "run_dbt", lambda args: calls["dbt"].append(args))

    def fake_classify(settings):
        calls["dbt"].append("classify")
        return {"labelled": 2}

    monkeypatch.setattr(handlers, "classify_headlines", fake_classify)

    def fake_group(settings):
        calls["dbt"].append("group")
        return {"grouped": 3}

    monkeypatch.setattr(handlers, "group_stories", fake_group)
    monkeypatch.setattr(handlers, "TransformLock", lambda settings, owner: calls["lock"])

    def fake_maintain(athena, settings):
        calls["maintained"] += 1

    def fake_export(settings):
        calls["exported"] += 1
        return {"run_id": "r1", "data_until_utc": "2026-12-09T15:15:00", "tables": {}}

    monkeypatch.setattr(handlers, "maintain_tables", fake_maintain)
    monkeypatch.setattr(serving.athena, "export_marts_athena", fake_export)
    monkeypatch.setattr(serving.athena, "Athena", lambda *args: None)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-1")
    return calls


def test_hourly_transform_runs_the_map_path_then_exports(handlers, transform_env):
    result = handlers.transform({"mode": "hourly"})

    # The headlines of new stories are labelled (ADR-0011) and the stories grouped by
    # event (ADR-0012) between the two passes.
    assert transform_env["dbt"] == [
        ["run", "--selector", "hourly_before_labels"],
        "classify",
        "group",
        ["run", "--select", "mart_map_stories+", "mart_map_story_events+"],
    ]
    assert result["headlines"] == {"labelled": 2}
    assert result["story_groups"] == {"grouped": 3}
    assert (transform_env["maintained"], transform_env["exported"]) == (0, 1)
    assert transform_env["lock"].released
    assert result["status"] == "ok" and result["run_id"] == "r1"


def test_daily_transform_builds_everything_and_compacts(handlers, transform_env):
    handlers.transform({"mode": "daily", "vars": {"bronze_lookback_days": 7}})

    dbt_vars = ["--vars", '{"bronze_lookback_days": 7}']
    map_stories = ["mart_map_stories+", "mart_map_story_events+"]
    assert transform_env["dbt"] == [
        ["build", "--exclude", *map_stories, *dbt_vars],
        "classify",
        "group",
        ["build", "--select", *map_stories, *dbt_vars],
    ]
    assert (transform_env["maintained"], transform_env["exported"]) == (1, 1)


def test_transform_skips_while_another_run_holds_the_lock(handlers, transform_env):
    transform_env["lock"] = FakeLock(free=False)

    assert handlers.transform({"mode": "hourly"})["status"] == "skipped"
    assert transform_env["dbt"] == []


def test_failed_dbt_releases_the_lock_and_skips_the_export(handlers, transform_env, monkeypatch):
    def failing_dbt(args):
        raise RuntimeError("dbt run failed")

    monkeypatch.setattr(handlers, "run_dbt", failing_dbt)

    with pytest.raises(RuntimeError, match="dbt run failed"):
        handlers.transform({"mode": "hourly"})
    assert transform_env["lock"].released
    assert transform_env["exported"] == 0


def test_a_failed_classification_leaves_the_map_to_the_word_list(handlers, settings, monkeypatch):
    import serving.athena

    def broken_athena(*args):
        raise RuntimeError("AccessDenied")

    monkeypatch.setattr(serving.athena, "Athena", broken_athena)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-1")

    assert handlers.classify_headlines(settings) == {"error": "RuntimeError: AccessDenied"}


def test_a_failed_grouping_leaves_the_stories_apart(handlers, settings, monkeypatch):
    import serving.athena

    def broken_athena(*args):
        raise RuntimeError("AccessDenied")

    monkeypatch.setattr(serving.athena, "Athena", broken_athena)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-1")

    assert handlers.group_stories(settings) == {"error": "RuntimeError: AccessDenied"}


def test_unknown_mode_is_rejected(handlers):
    with pytest.raises(ValueError, match="weekly"):
        handlers.transform({"mode": "weekly"})


def test_lock_admits_one_run_at_a_time(handlers, settings, s3_uri, moto_endpoint, monkeypatch):
    import boto3

    s3 = boto3.client("s3", endpoint_url=f"http://{moto_endpoint}", region_name="us-east-1")
    lake_settings = settings.model_copy(update={"lake_uri": s3_uri})
    first = handlers.TransformLock(lake_settings, owner="first", s3=s3)
    second = handlers.TransformLock(lake_settings, owner="second", s3=s3)

    assert first.acquire()
    assert not second.acquire()
    first.release()
    assert second.acquire()

    # A lock older than any possible run was left by a killed one: it can be taken over.
    monkeypatch.setattr(handlers, "LOCK_STALE_AFTER", timedelta(seconds=-1))
    assert first.acquire()


def test_slow_sources_tries_every_source_and_reports_failures(handlers, monkeypatch):
    import ingestion.geonames
    import ingestion.ucdp
    import ingestion.worldbank

    def broken(settings):
        raise OSError("worldbank down")

    fetched = []
    monkeypatch.setattr(ingestion.worldbank, "fetch_indicators", broken)
    monkeypatch.setattr(ingestion.ucdp, "fetch_releases", lambda settings: fetched.append("ucdp"))
    monkeypatch.setattr(
        ingestion.geonames, "fetch_cities", lambda settings: fetched.append("geonames")
    )

    with pytest.raises(RuntimeError, match="worldbank"):
        handlers.slow_sources({})
    assert fetched == ["ucdp", "geonames"]


def test_maintenance_compacts_then_vacuums_each_merged_table(handlers, settings):
    class Recorder:
        def __init__(self):
            self.statements = []

        def run(self, sql):
            self.statements.append(sql)

    athena = Recorder()
    handlers.maintain_tables(athena, settings.model_copy(update={"schema_prefix": "parity_"}))

    assert athena.statements[:2] == [
        "optimize parity_marts.fct_events rewrite data using bin_pack "
        "where date_added_day >= current_date - interval '7' day",
        "vacuum parity_marts.fct_events",
    ]
    assert athena.statements[2:] == [
        "optimize parity_intermediate.int_country_daily_signals rewrite data using bin_pack",
        "vacuum parity_intermediate.int_country_daily_signals",
        "optimize parity_marts.agg_country_daily_news rewrite data using bin_pack",
        "vacuum parity_marts.agg_country_daily_news",
    ]
