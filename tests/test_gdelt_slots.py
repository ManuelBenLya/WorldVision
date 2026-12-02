from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from ingestion.gdelt import core
from ingestion.gdelt.events import EVENTS
from ingestion.gdelt.gkg import GKG


def test_floor_to_slot_rounds_down_to_quarter_hour():
    ts = datetime(2026, 12, 1, 10, 44, 59, 123, tzinfo=UTC)
    assert core.floor_to_slot(ts) == datetime(2026, 12, 1, 10, 30, tzinfo=UTC)


def test_floor_to_slot_converts_to_utc():
    madrid = timezone(timedelta(hours=1))
    ts = datetime(2026, 12, 1, 11, 7, tzinfo=madrid)
    assert core.floor_to_slot(ts) == datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


def test_naive_datetimes_are_assumed_utc():
    assert core.floor_to_slot(datetime(2026, 12, 1, 10, 16)) == datetime(
        2026, 12, 1, 10, 15, tzinfo=UTC
    )


def test_iter_slots_is_half_open_and_aligned():
    start = datetime(2026, 12, 1, 10, 5, tzinfo=UTC)
    end = datetime(2026, 12, 1, 11, 0, tzinfo=UTC)
    slots = list(core.iter_slots(start, end))
    assert [s.minute for s in slots] == [15, 30, 45]


def test_iter_slots_includes_aligned_start():
    start = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    slots = list(core.iter_slots(start, start + timedelta(hours=1)))
    assert len(slots) == 4
    assert slots[0] == start


def test_slot_id_roundtrip():
    ts = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)
    assert core.slot_id(ts) == "20261201210000"
    assert core.parse_slot_id("20261201210000") == ts


def test_remote_url_per_feed():
    ts = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)
    assert (
        core.remote_url(EVENTS, ts, "https://data.gdeltproject.org/gdeltv2/")
        == "https://data.gdeltproject.org/gdeltv2/20261201210000.export.CSV.zip"
    )
    assert (
        core.remote_url(GKG, ts, "https://data.gdeltproject.org/gdeltv2")
        == "https://data.gdeltproject.org/gdeltv2/20261201210000.gkg.csv.zip"
    )


def test_bronze_path_is_hive_partitioned_by_date():
    ts = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)
    path = core.bronze_path(Path("/lake"), EVENTS, ts)
    assert path == Path("/lake/bronze/gdelt_events/date=2026-12-01/20261201210000.parquet")
    assert core.bronze_path(Path("/lake"), GKG, ts).parent.parent.name == "gdelt_gkg"
