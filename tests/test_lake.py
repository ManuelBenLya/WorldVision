"""The lake writes the same keys to a local directory and to S3 (a local moto server)."""

from datetime import UTC, datetime

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import responses
from conftest import SAMPLE_VALID_ROWS

from ingestion.gdelt import core
from ingestion.gdelt.events import EVENTS

KEY = "bronze/things/date=2026-12-01/a.parquet"
SLOT = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)


def test_write_then_exists_and_list(lake_settings):
    lake = lake_settings.lake
    assert not lake.exists(KEY)
    assert lake.list_names("bronze/things/date=2026-12-01") == set()

    lake.write_parquet(pa.table({"value": ["x", "y"]}), KEY)

    assert lake.exists(KEY)
    assert lake.list_names("bronze/things/date=2026-12-01") == {"a.parquet"}
    assert pq.read_table(lake.path(KEY), filesystem=lake.fs)["value"].to_pylist() == ["x", "y"]


def test_location_names_the_backend(lake_settings):
    location = lake_settings.lake.location(KEY)
    if lake_settings.lake_uri:
        assert location.startswith("s3://lake-") and location.endswith(KEY)
    else:
        assert location == str(lake_settings.lake_dir.resolve() / KEY)


@responses.activate
def test_ingestion_writes_to_the_configured_lake(lake_settings, sample_zip_bytes):
    nxt = SLOT + core.SLOT
    for slot in (SLOT, nxt):
        responses.get(
            core.remote_url(EVENTS, slot, lake_settings.gdelt_base_url), body=sample_zip_bytes
        )

    first = core.ingest_slot(EVENTS, SLOT, lake_settings)
    assert (first.status, first.rows) == ("loaded", SAMPLE_VALID_ROWS)
    assert core.ingest_slot(EVENTS, SLOT, lake_settings).status == "skipped"

    summary = core.summarize(core.ingest_slots(EVENTS, [SLOT, nxt], lake_settings))
    assert (summary["skipped"], summary["loaded"]) == (1, 1)
    assert len(responses.calls) == 2  # the existing slot was never downloaded again


def test_small_files_and_directories(lake_settings):
    """What the serving export needs: a manifest written in one go, and run folders."""
    lake = lake_settings.lake
    assert lake.list_dirs("serving/runs") == []

    for body in (b'{"run": 1}', b'{"run": 2}'):
        lake.write_bytes(body, "serving/_manifest.json", content_type="application/json")
    assert lake.read_bytes("serving/_manifest.json") == b'{"run": 2}'
    # The news chat waits for its first export on this (ask/source.py).
    with pytest.raises(FileNotFoundError):
        lake.read_bytes("ask/_manifest.json")

    for run in ("r2", "r1"):
        lake.write_parquet(pa.table({"value": [1]}), f"serving/runs/{run}/table/part.parquet")
    assert lake.list_dirs("serving/runs") == ["r1", "r2"]

    lake.delete_dir("serving/runs/r1")
    assert lake.list_dirs("serving/runs") == ["r2"]
