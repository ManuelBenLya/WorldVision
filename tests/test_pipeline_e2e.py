"""End-to-end integration test on the fixtures:

fixture → bronze → dbt build (full, then incremental) → serving export (manifest v2).
The web app's Playwright tests (web/e2e) render the pages on the same export in CI.
"""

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
    from enrichment import headlines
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
    headlines.load_file(FIXTURES / "headline_classes.csv", settings.lake)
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
    for name in ("map_points", "story_details", "story_events", "countries", "country_daily"):
        assert manifest["tables"][name]["rows"] > 0, name


def test_listed_files_hold_the_listed_rows(exported):
    serving, manifest = exported
    for name, table in manifest["tables"].items():
        rows = sum(pq.read_metadata(serving / file["path"]).num_rows for file in table["files"])
        assert rows == table["rows"] == sum(file["rows"] for file in table["files"]), name


def test_story_details_sit_in_the_shard_the_web_app_computes(exported):
    serving, manifest = exported
    # The same formula as web/src/data/shard.ts.
    hex_digits = "0123456789abcdef"
    for file in manifest["tables"]["story_details"]["files"]:
        for story_id in pq.read_table(serving / file["path"], columns=["story_id"])[0].to_pylist():
            shard = hex_digits.index(story_id[0]) * 4 + hex_digits.index(story_id[1]) % 4
            assert shard == file["partition"], story_id


def test_map_points_are_partitioned_by_the_day_they_were_last_seen(exported):
    serving, manifest = exported
    for file in manifest["tables"]["map_points"]["files"]:
        days = pq.read_table(serving / file["path"], columns=["last_seen"])[0].to_pylist()
        assert {day.date().isoformat() for day in days} == {file["partition"]}
