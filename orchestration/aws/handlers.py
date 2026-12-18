"""AWS Lambda entry points of the pipeline (ADR-0006).

One container image (``orchestration/aws/Dockerfile``) serves four functions. The
pipeline's three are started by EventBridge schedules that pass the scheduled time in the
event:

- ``ingest``: one GDELT feed (``{"feed": "events" | "gkg"}``) over the overlapping window
  around the scheduled time, every 15 minutes, as the Airflow DAG does locally. With
  ``"start"`` and ``"end"`` (UTC) it loads that range instead: a backfill run by hand,
  about one day of GKG per invocation;
- ``transform``: dbt on Athena, then the serving export. ``{"mode": "hourly"}`` runs
  only the map path (selector ``hourly``); ``{"mode": "daily"}`` runs the full
  ``dbt build`` with tests and compacts the merged Iceberg tables. Either way dbt runs in
  two passes: between them, an LLM reads the headlines of new map stories for their type
  and place (ADR-0011), and an embedding model groups the stories about the same event
  (ADR-0012), so the map stories built in the second pass already use both. An
  optional ``"vars"`` object goes to dbt, e.g. ``{"bronze_lookback_days": 7}`` after a
  backfill;
- ``slow_sources``: World Bank, UCDP and GeoNames cities into bronze, monthly;
- ``ask``: the news chat (ADR-0014). Its function URL, behind CloudFront's ``/api/*``,
  answers the visitors' questions; once a week, ``{"mode": "examples"}`` answers the
  example questions.

``transform`` reserves one execution, the equivalent of Airflow's ``max_active_runs=1``
(pipeline.tf); a lock object in S3, from when the account's quota allowed no reservation,
still keeps two runs from writing the same tables at once.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ingestion.gdelt import core
from ingestion.gdelt.events import EVENTS
from ingestion.gdelt.gkg import GKG
from ingestion.settings import Settings

logging.getLogger().setLevel(logging.INFO)
logging.getLogger("botocore").setLevel(logging.WARNING)  # one line per client otherwise
log = logging.getLogger("worldvision.lambda")

FEEDS = {"events": EVENTS, "gkg": GKG}
SCHEDULE_INTERVAL = timedelta(minutes=15)

DBT_PROJECT = Path(__file__).resolve().parent / "transform"
DBT_WORK_DIR = Path("/tmp/dbt")  # the only writable path in Lambda

# The merged Iceberg tables and, for OPTIMIZE, the partitions recent merges touched.
MAINTAINED_TABLES = {
    "marts.fct_events": "date_added_day >= current_date - interval '7' day",
    "intermediate.int_country_daily_signals": None,
    # Each hourly run deletes and appends the days still in the map window.
    "marts.agg_country_daily_news": None,
}

# Built after the headline labels and the story groups: the map stories, their events,
# and what reads them.
MAP_STORIES = ["mart_map_stories+", "mart_map_story_events+"]

LOCK_KEY = "pipeline/transform.lock"
# A function stops after 15 minutes, so an older lock was left by a run that was killed.
LOCK_STALE_AFTER = timedelta(minutes=16)


def scheduled_time(event: dict) -> datetime:
    """The time EventBridge Scheduler planned the run for; now for manual runs."""
    value = event.get("scheduled_time")
    return datetime.fromisoformat(value).astimezone(UTC) if value else datetime.now(UTC)


def ingest(event: dict, context: Any = None) -> dict:
    feed = FEEDS[event["feed"]]
    if "start" in event:
        return backfill(feed, event["start"], event["end"])
    end = scheduled_time(event)
    # Raises if any slot failed: the function errors and the alarm counts it. The next
    # run's window overlaps this one and fills the gap.
    summary = core.ingest_window(feed, Settings(), start=end - SCHEDULE_INTERVAL, end=end)
    log.info("%s window ending %s: %s", feed, end.isoformat(), summary)
    return summary


def backfill(feed: core.Feed, start: str, end: str) -> dict:
    """Every slot in [start, end), skipping those already in bronze."""
    start_ts = core.to_utc(datetime.fromisoformat(start))
    end_ts = core.to_utc(datetime.fromisoformat(end))
    results = core.ingest_slots(feed, core.iter_slots(start_ts, end_ts), Settings())
    summary = core.summarize(results)
    log.info("%s backfill %s → %s: %s", feed, start_ts, end_ts, summary)
    if summary["failed"]:
        raise core.IngestWindowError(f"Some {feed} slots failed: run the same range again")
    return summary


def ask(event: dict, context: Any = None) -> dict:
    from ask.service import lambda_entry

    return lambda_entry(event, context)


def slow_sources(event: dict, context: Any = None) -> dict:
    from ingestion.geonames import fetch_cities
    from ingestion.ucdp import fetch_releases
    from ingestion.worldbank import fetch_indicators

    settings = Settings()
    results, failed = {}, []
    # One source failing must not stop the others.
    sources = (
        ("worldbank", fetch_indicators),
        ("ucdp", fetch_releases),
        ("geonames", fetch_cities),
    )
    for name, fetch in sources:
        try:
            results[name] = fetch(settings)
        except Exception:
            log.exception("%s failed", name)
            failed.append(name)
    if failed:
        raise RuntimeError(f"Slow sources failed: {', '.join(failed)}")
    return results


def transform(event: dict, context: Any = None) -> dict:
    from serving.athena import Athena, export_marts_athena
    from serving.contract import summary

    mode = event.get("mode", "hourly")
    if mode not in ("hourly", "daily"):
        raise ValueError(f"Unknown transform mode: {mode}")
    settings = Settings()
    lock = TransformLock(settings, owner=getattr(context, "aws_request_id", "manual"))
    if not lock.acquire():
        log.warning("Another transform run holds %s: skipping this one", LOCK_KEY)
        return {"status": "skipped", "mode": mode}
    try:
        dbt_vars = ["--vars", json.dumps(event["vars"])] if event.get("vars") else []
        if mode == "daily":
            run_dbt(["build", "--exclude", *MAP_STORIES, *dbt_vars])
        else:
            run_dbt(["run", "--selector", "hourly_before_labels", *dbt_vars])
        headlines = classify_headlines(settings)
        groups = group_stories(settings)
        run_dbt(["build" if mode == "daily" else "run", "--select", *MAP_STORIES, *dbt_vars])
        if mode == "daily":
            import boto3

            maintain_tables(Athena(settings.athena_workgroup, boto3.client("athena")), settings)
        manifest = export_marts_athena(settings)
    finally:
        lock.release()
    return {
        "status": "ok",
        "mode": mode,
        "headlines": headlines,
        "story_groups": groups,
        **summary(manifest),
    }


def classify_headlines(settings: Settings) -> dict:
    """Type and place for the map stories that need them (ADR-0011). A failure here leaves
    those stories with the word list's colour and GDELT's place until the next run: it
    never stops the map."""
    import boto3

    from enrichment.headlines import MODELS, PENDING_SQL, HeadlineClassifier, classify_pending
    from serving.athena import Athena

    try:
        athena = Athena(settings.athena_workgroup, boto3.client("athena"))
        pending = athena.rows(
            PENDING_SQL.format(
                schema=f"{settings.schema_prefix}intermediate",
                limit=settings.classify_max_stories,
            )
        )
        classifier = HeadlineClassifier(
            MODELS[settings.classify_model], max_usd=settings.classify_max_usd
        )
        return classify_pending(pending, settings.lake, classifier)
    except Exception as exc:
        log.exception("Headline labelling failed: new stories keep the word list's colour")
        return {"error": f"{type(exc).__name__}: {exc}"}


def group_stories(settings: Settings) -> dict:
    """Group the new map stories about the same event (ADR-0012). A failure here leaves
    those stories apart, each a point of its own, until the next run: it never stops the
    map."""
    import boto3

    from enrichment.story_groups import PENDING_SQL, Embedder, group_pending
    from serving.athena import Athena

    try:
        athena = Athena(settings.athena_workgroup, boto3.client("athena"))
        pending = athena.rows(
            PENDING_SQL.format(
                schema=f"{settings.schema_prefix}intermediate",
                limit=settings.group_max_stories,
            )
        )
        return group_pending(pending, settings.lake, Embedder(max_usd=settings.group_max_usd))
    except Exception as exc:
        log.exception("Story grouping failed: new stories stay apart on the map")
        return {"error": f"{type(exc).__name__}: {exc}"}


def use_thread_locks() -> None:
    """Lambda has no /dev/shm, so multiprocessing locks cannot be created there.

    dbt asks for them (for its manifest and when it registers the adapter) but runs
    models in threads of one process, where threading locks do the same job. It must
    run before dbt is imported: dbt keeps references to the lock factories at import.
    """
    import multiprocessing
    import multiprocessing.context
    import threading

    multiprocessing.context.BaseContext.Lock = lambda self: threading.Lock()
    multiprocessing.context.BaseContext.RLock = lambda self: threading.RLock()
    multiprocessing.Lock = threading.Lock
    multiprocessing.RLock = threading.RLock


def run_dbt(args: list[str]) -> None:
    use_thread_locks()
    from dbt.cli.main import dbtRunner

    result = dbtRunner().invoke(
        [
            *args,
            "--project-dir",
            str(DBT_PROJECT),
            "--profiles-dir",
            str(DBT_PROJECT),
            "--target",
            "aws",
            "--target-path",
            str(DBT_WORK_DIR / "target"),
            "--log-path",
            str(DBT_WORK_DIR / "logs"),
            "--no-use-colors",
        ]
    )
    if not result.success:
        raise RuntimeError(f"dbt {args[0]} failed: {result.exception or 'see the log above'}")


def maintain_tables(athena: Any, settings: Settings) -> None:
    """Compact the small files and delete files that hourly merges leave in Iceberg."""
    for relation, where in MAINTAINED_TABLES.items():
        schema, table = relation.split(".")
        # Unquoted: Athena only recognises OPTIMIZE and VACUUM with plain names.
        name = f"{settings.schema_prefix}{schema}.{table}"
        athena.run(
            f"optimize {name} rewrite data using bin_pack" + (f" where {where}" if where else "")
        )
        # Expires snapshots older than the table's vacuum_max_snapshot_age_seconds
        # (5 days by default) and deletes the files only they referenced.
        athena.run(f"vacuum {name}")


class TransformLock:
    """An S3 object created with If-None-Match, so only one run can hold it."""

    def __init__(self, settings: Settings, *, owner: str, s3: Any = None) -> None:
        if s3 is None:
            import boto3

            s3 = boto3.client("s3")
        self.s3 = s3
        uri = urlparse(settings.lake_uri or "")
        if uri.scheme != "s3":
            raise ValueError("The transform lock needs WORLDVISION_LAKE_URI=s3://<bucket>")
        base = uri.path.strip("/")
        self.bucket = uri.netloc
        self.key = f"{base}/{LOCK_KEY}" if base else LOCK_KEY
        self.owner = owner

    def _put(self, **condition: str) -> None:
        body = json.dumps({"owner": self.owner, "acquired_at": datetime.now(UTC).isoformat()})
        self.s3.put_object(Bucket=self.bucket, Key=self.key, Body=body.encode(), **condition)

    def acquire(self) -> bool:
        from botocore.exceptions import ClientError

        try:
            self._put(IfNoneMatch="*")
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in (
                "PreconditionFailed",
                "ConditionalRequestConflict",
            ):
                raise
        try:
            head = self.s3.head_object(Bucket=self.bucket, Key=self.key)
        except ClientError:
            return False  # released in the meantime: let the next run go
        age = datetime.now(UTC) - head["LastModified"]
        if age < LOCK_STALE_AFTER:
            return False
        log.warning("Taking over a lock left %s ago by a run that did not finish", age)
        try:
            # If-Match: if two runs find the same stale lock, only one replaces it.
            self._put(IfMatch=head["ETag"])
        except ClientError:
            return False
        return True

    def release(self) -> None:
        self.s3.delete_object(Bucket=self.bucket, Key=self.key)
