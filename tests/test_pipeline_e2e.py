"""End-to-end integration test on the fixtures:

fixture → bronze → dbt build (full, then incremental) → serving export (manifest v2).
The web app's Playwright tests (web/e2e) render the pages on the same export in CI.
"""

import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from conftest import FIXTURES

ROOT = Path(__file__).resolve().parent.parent
DBT = Path(sys.executable).parent / "dbt"

pytestmark = pytest.mark.skipif(not DBT.exists(), reason="dbt not installed")


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    from enrichment import headlines, story_groups
    from ingestion import ucdp, worldbank
    from ingestion.gdelt import core
    from ingestion.gdelt.events import EVENTS
    from ingestion.gdelt.gkg import GKG
    from ingestion.settings import Settings
    from serving.export import export_marts

    data_dir = tmp_path_factory.mktemp("data")
    settings = Settings(data_dir=data_dir)
    core.ingest_file(EVENTS, FIXTURES / "20261201210000.export.CSV", settings)
    core.ingest_file(GKG, FIXTURES / "20261201210000.gkg.csv", settings)
    worldbank.load_file(FIXTURES / "worldbank_indicators.json", settings)
    ucdp.load_file(FIXTURES / "GEDEvent_v26_0_10.csv", settings)
    headlines.load_file(FIXTURES / "headline_labels.csv", settings.lake)
    story_groups.load_file(FIXTURES / "story_groups.csv", settings.lake)
    (data_dir / "warehouse").mkdir()

    env = {**os.environ, "WORLDVISION_DATA_DIR": str(data_dir)}
    # Copy the dbt project to keep the repo's transform/target clean.
    project = data_dir / "transform"
    shutil.copytree(
        ROOT / "transform", project, ignore=shutil.ignore_patterns("target", "logs", ".user.yml")
    )
    if not (project / "dbt_packages").exists():
        subprocess.run([DBT, "deps", "--profiles-dir", "."], cwd=project, env=env, check=True)
    # Twice: the second build takes the incremental path, which has its own SQL.
    for _ in range(2):
        result = subprocess.run(
            [DBT, "build", "--profiles-dir", ".", "--no-use-colors"],
            cwd=project,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout[-3000:]

    return data_dir / "serving", export_marts(settings)


def test_every_web_table_is_exported(exported):
    _, manifest = exported
    assert manifest["version"] == 2
    assert manifest["data_until_utc"] == "2026-12-01T21:00:00"
    tables = ("map_points", "story_details", "story_events", "story_headlines", "countries")
    for name in (*tables, "country_daily_news"):
        assert manifest["tables"][name]["rows"] > 0, name


def test_violence_risk_uses_only_what_was_published(exported):
    serving, manifest = exported
    [file] = manifest["tables"]["country_violence_risk"]["files"]
    rows = pq.read_table(serving / file["path"]).to_pylist()
    # The fixture's deaths are of October 2026, so December is the last month scored. The
    # World Bank estimate is 2024's: 2025's was not out.
    [usa] = [r for r in rows if (r["country_iso3"], str(r["month_start"])) == ("USA", "2026-12-01")]
    assert (usa["deaths_3m"], usa["deaths_12m"], usa["stability_year"]) == (3, 3, 2024)
    odds = -6.6009 + (0.5657 + 0.6692) * math.log(4) - 0.6231 * 0.05
    assert usa["violence_risk"] == pytest.approx(1 / (1 + math.exp(-odds)))
    # November does not know October's deaths.
    [before] = [
        r for r in rows if (r["country_iso3"], str(r["month_start"])) == ("USA", "2026-11-01")
    ]
    assert before["deaths_12m"] == 0


def test_listed_files_hold_the_listed_rows(exported):
    serving, manifest = exported
    for name, table in manifest["tables"].items():
        rows = sum(pq.read_metadata(serving / file["path"]).num_rows for file in table["files"])
        assert rows == table["rows"] == sum(file["rows"] for file in table["files"]), name


@pytest.mark.parametrize("table", ["story_details", "story_events", "story_headlines"])
def test_story_rows_sit_in_the_shard_the_web_app_computes(exported, table):
    serving, manifest = exported
    # The same formula as web/src/data/shard.ts.
    hex_digits = "0123456789abcdef"
    for file in manifest["tables"][table]["files"]:
        for story_id in pq.read_table(serving / file["path"], columns=["story_id"])[0].to_pylist():
            shard = hex_digits.index(story_id[0]) * 4 + hex_digits.index(story_id[1]) % 4
            assert shard == file["partition"], story_id


def test_stories_about_the_same_event_are_one_point(exported):
    # The fixture groups the Charlotte story with the Epstein one as if they were one event
    # (tests/fixtures/story_groups.csv), and labels both politics so the group keeps the
    # Politics colour the web tests look for: one point that stands for both, and the
    # other headline listed.
    serving, manifest = exported
    points = [
        row
        for file in manifest["tables"]["map_points"]["files"]
        for row in pq.read_table(serving / file["path"]).to_pylist()
    ]
    [grouped] = [point for point in points if point["n_stories"] == 2]
    [file] = manifest["tables"]["story_headlines"]["files"]
    [other] = pq.read_table(serving / file["path"]).to_pylist()
    assert other["story_id"] == grouped["story_id"]
    assert {grouped["title"], other["title"]} == {
        "House to vote on a bill compelling the release of more Epstein records",
        "Judge lowers bond for mother charged after daughter found alone in Charlotte",
    }


def test_map_points_are_partitioned_by_the_day_they_were_last_seen(exported):
    serving, manifest = exported
    for file in manifest["tables"]["map_points"]["files"]:
        days = pq.read_table(serving / file["path"], columns=["last_seen"])[0].to_pylist()
        assert {day.date().isoformat() for day in days} == {file["partition"]}


def test_the_chat_reads_the_stories_the_export_writes(exported):
    # The news chat's stories (ADR-0014) go to the private ask/ prefix, in the same run.
    from ask.index import Query
    from ask.source import IndexSource
    from ingestion.lake import open_lake

    serving, manifest = exported
    source = IndexSource(open_lake(str(serving.parent)))
    index = source.get()
    assert source.run_id == manifest["run_id"]
    assert index.n == manifest["tables"]["story_details"]["rows"]
    [grouped] = [s for s in index.search(Query(), limit=100) if s.n_headlines == 2]
    assert {grouped.title, *grouped.other_titles} == {
        "House to vote on a bill compelling the release of more Epstein records",
        "Judge lowers bond for mother charged after daughter found alone in Charlotte",
    }
