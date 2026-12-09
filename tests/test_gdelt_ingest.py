import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import pyarrow.parquet as pq
import pytest
import requests
import responses
from conftest import SAMPLE_CSV, SAMPLE_VALID_ROWS

from ingestion.gdelt import core
from ingestion.gdelt.events import EVENTS

SLOT = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)


def _url(settings, slot=SLOT):
    return core.remote_url(EVENTS, slot, settings.gdelt_base_url)


def _stored(settings, slot=SLOT) -> bool:
    return settings.lake.exists(core.bronze_key(EVENTS, slot))


@responses.activate
def test_ingest_slot_writes_partitioned_parquet(settings, sample_zip_bytes):
    responses.get(_url(settings), body=sample_zip_bytes)

    result = core.ingest_slot(EVENTS, SLOT, settings)

    assert result.status == "loaded"
    assert result.rows == SAMPLE_VALID_ROWS
    assert result.invalid_rows == 1
    assert result.path == str(settings.lake_dir.resolve() / core.bronze_key(EVENTS, SLOT))
    assert pq.read_table(result.path).num_rows == SAMPLE_VALID_ROWS
    # no orphan temporary files
    path = Path(result.path)
    assert [p.name for p in path.parent.iterdir()] == [path.name]


@responses.activate
def test_ingest_slot_missing_file_is_not_an_error(settings):
    responses.get(_url(settings), status=404)
    result = core.ingest_slot(EVENTS, SLOT, settings)
    assert result.status == "missing"
    assert not _stored(settings)


@responses.activate
def test_ingest_slot_skips_existing_unless_overwrite(settings, sample_zip_bytes):
    responses.get(_url(settings), body=sample_zip_bytes)

    assert core.ingest_slot(EVENTS, SLOT, settings).status == "loaded"
    assert core.ingest_slot(EVENTS, SLOT, settings).status == "skipped"
    assert len(responses.calls) == 1

    assert core.ingest_slot(EVENTS, SLOT, settings, overwrite=True).status == "loaded"
    assert len(responses.calls) == 2


@responses.activate
def test_ingest_slot_verifies_md5(settings, sample_zip_bytes):
    responses.get(_url(settings), body=sample_zip_bytes)
    with pytest.raises(core.ChecksumMismatchError):
        core.ingest_slot(EVENTS, SLOT, settings, expected_md5="0" * 32)
    assert not _stored(settings)

    good = hashlib.md5(sample_zip_bytes).hexdigest()
    assert core.ingest_slot(EVENTS, SLOT, settings, expected_md5=good).status == "loaded"


@responses.activate
def test_ingest_slots_range_and_summary(settings, sample_zip_bytes):
    slots = [SLOT + timedelta(minutes=15 * i) for i in range(3)]
    responses.get(_url(settings, slots[0]), body=sample_zip_bytes)
    responses.get(_url(settings, slots[1]), status=404)
    responses.get(_url(settings, slots[2]), body=sample_zip_bytes)

    results = core.ingest_slots(EVENTS, slots, settings)
    summary = core.summarize(results)

    assert summary == {
        "loaded": 2,
        "skipped": 0,
        "missing": 1,
        "failed": 0,
        "rows": 2 * SAMPLE_VALID_ROWS,
        "invalid_rows": 2,
    }


@responses.activate
def test_ingest_slots_network_error_does_not_abort_the_rest(settings, sample_zip_bytes):
    slots = [SLOT, SLOT + timedelta(minutes=15)]
    responses.get(_url(settings, slots[0]), body=requests.ReadTimeout("Read timed out."))
    responses.get(_url(settings, slots[1]), body=sample_zip_bytes)

    summary = core.summarize(core.ingest_slots(EVENTS, slots, settings))

    assert (summary["loaded"], summary["failed"]) == (1, 1)
    assert not _stored(settings, slots[0])


@responses.activate
def test_ingest_window_adds_margins_and_reports_problems(settings, sample_zip_bytes):
    start, end = SLOT, SLOT + timedelta(minutes=15)
    window = list(core.iter_slots(start - core.WINDOW_BEFORE, end + core.WINDOW_AFTER))
    assert (window[0], window[-1]) == (SLOT - timedelta(hours=1), SLOT + timedelta(minutes=30))
    for slot in window:
        responses.get(_url(settings, slot), status=404)

    with pytest.raises(core.IngestWindowError, match="published no slot"):
        core.ingest_window(EVENTS, settings, start=start, end=end)

    responses.replace(responses.GET, _url(settings), body=sample_zip_bytes)
    summary = core.ingest_window(EVENTS, settings, start=start, end=end)
    assert (summary["loaded"], summary["missing"]) == (1, len(window) - 1)

    responses.replace(
        responses.GET, _url(settings, window[0]), body=requests.ConnectionError("unreachable")
    )
    with pytest.raises(core.IngestWindowError, match="failed"):
        core.ingest_window(EVENTS, settings, start=start, end=end)


@responses.activate
def test_ingest_latest_uses_lastupdate_and_md5(settings, sample_zip_bytes):
    md5 = hashlib.md5(sample_zip_bytes).hexdigest()
    responses.get(
        f"{settings.gdelt_base_url}/lastupdate.txt",
        body=f"{len(sample_zip_bytes)} {md5} http://gdelt.test/gdeltv2/20261201210000.export.CSV.zip\n",
    )
    responses.get(_url(settings), body=sample_zip_bytes)

    result = core.ingest_latest(EVENTS, settings)

    assert result.status == "loaded"
    assert result.slot == SLOT


def test_ingest_file_is_idempotent_and_queryable_with_duckdb(settings):
    first = core.ingest_file(EVENTS, SAMPLE_CSV, settings)
    second = core.ingest_file(EVENTS, SAMPLE_CSV, settings)
    assert first.path == second.path

    glob = settings.lake_dir / "bronze" / "gdelt_events" / "*" / "*.parquet"
    [(rows, partition)] = duckdb.sql(
        f"select count(*), any_value(date) from read_parquet('{glob}', hive_partitioning=true)"
    ).fetchall()
    assert rows == SAMPLE_VALID_ROWS  # overwrites, never duplicates
    assert str(partition) == "2026-12-01"
