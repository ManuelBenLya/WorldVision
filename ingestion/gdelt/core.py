"""Shared ingestion engine for the GDELT 2.0 files published every 15 minutes.

Each file type (Events, GKG and, in the future, their ``translation`` variants) is a
:class:`Feed`: a URL suffix, a bronze table and a parse function. Everything else
(slots, download, MD5 check, atomic idempotent writes) is shared.

Design (see ADR-0002):

* **One Parquet per slot**: ``bronze/<feed>/date=YYYY-MM-DD/<slot>.parquet``. Reprocessing
  overwrites the same file, so ingestion is idempotent.
* **Bronze = text**: typing happens in dbt.
* **Atomic writes**, to a local directory or to S3 (see :mod:`ingestion.lake`).
"""

from __future__ import annotations

import hashlib
import io
import logging
import zipfile
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

import pyarrow as pa
import requests

from ingestion.http import thread_session
from ingestion.settings import Settings

log = logging.getLogger(__name__)

SLOT = timedelta(minutes=15)
# Margin around a scheduled interval: slot names run ahead of the clock, and the overlap
# lets each run recover what earlier runs missed.
WINDOW_BEFORE = timedelta(hours=1)
WINDOW_AFTER = timedelta(minutes=30)

META_SOURCE_FILE = "_source_file"
META_SLOT_TS = "_slot_ts"
META_INGESTED_AT = "_ingested_at"
META_COLUMNS = (META_SOURCE_FILE, META_SLOT_TS, META_INGESTED_AT)


class ChecksumMismatchError(RuntimeError):
    """The downloaded file's MD5 does not match the one published by GDELT."""


class IngestWindowError(RuntimeError):
    """Some slots of a scheduled window failed, or GDELT published none of them."""


# A parser takes the decompressed payload and returns (table, rejected_rows).
Parser = Callable[[bytes], tuple[pa.Table, int]]


@dataclass(frozen=True)
class Feed:
    name: str  # bronze table name
    suffix: str  # e.g. ".export.CSV.zip"
    parse: Parser

    def __str__(self) -> str:
        return self.name


# --------------------------------------------------------------------------- slots


def to_utc(ts: datetime) -> datetime:
    return ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts.astimezone(UTC)


def floor_to_slot(ts: datetime) -> datetime:
    ts = to_utc(ts)
    return ts.replace(minute=ts.minute - ts.minute % 15, second=0, microsecond=0)


def iter_slots(start: datetime, end: datetime) -> Iterator[datetime]:
    """15-minute slots in the [start, end) interval."""
    slot = floor_to_slot(start)
    if slot < to_utc(start):
        slot += SLOT
    end = to_utc(end)
    while slot < end:
        yield slot
        slot += SLOT


def slot_id(ts: datetime) -> str:
    return to_utc(ts).strftime("%Y%m%d%H%M%S")


def parse_slot_id(value: str) -> datetime:
    return datetime.strptime(value, "%Y%m%d%H%M%S").replace(tzinfo=UTC)


def slot_from_filename(name: str) -> datetime:
    return parse_slot_id(name.split(".", 1)[0])


def remote_url(feed: Feed, ts: datetime, base_url: str) -> str:
    return f"{base_url.rstrip('/')}/{slot_id(ts)}{feed.suffix}"


def partition_key(feed: Feed, ts: datetime) -> str:
    return f"bronze/{feed.name}/date={to_utc(ts):%Y-%m-%d}"


def bronze_key(feed: Feed, ts: datetime) -> str:
    """Lake key of a slot's Parquet file (see :mod:`ingestion.lake`)."""
    return f"{partition_key(feed, ts)}/{slot_id(ts)}.parquet"


# --------------------------------------------------------------------------- lastupdate


@dataclass(frozen=True)
class RemoteFile:
    url: str
    size: int
    md5: str

    @property
    def name(self) -> str:
        return self.url.rsplit("/", 1)[-1]

    @property
    def slot(self) -> datetime:
        return slot_from_filename(self.name)


def parse_lastupdate(text: str) -> list[RemoteFile]:
    """Parse ``lastupdate.txt``: lines of ``<size> <md5> <url>``.

    GDELT announces ``http://`` URLs that 301 to ``https://``; we normalize them.
    """
    files = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 3:
            continue
        size, md5, url = parts
        files.append(RemoteFile(url=url.replace("http://", "https://", 1), size=int(size), md5=md5))
    return files


def fetch_latest(
    feed: Feed, settings: Settings, session: requests.Session | None = None
) -> RemoteFile:
    session = session or thread_session()
    resp = session.get(f"{settings.gdelt_base_url.rstrip('/')}/lastupdate.txt", timeout=60)
    resp.raise_for_status()
    for remote in parse_lastupdate(resp.text):
        if remote.name.endswith(feed.suffix):
            return remote
    raise RuntimeError(f"lastupdate.txt announces no file ending in {feed.suffix}")


# --------------------------------------------------------------------------- download and parse


def download(url: str, session: requests.Session, timeout: float) -> bytes | None:
    """Download a file. Return ``None`` if it does not exist (GDELT has empty slots)."""
    resp = session.get(url, timeout=timeout)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return resp.content


def read_payload(data: bytes) -> bytes:
    """Accept the original GDELT ZIP or an already decompressed CSV."""
    if not zipfile.is_zipfile(io.BytesIO(data)):
        return data
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = zf.namelist()
        if len(names) != 1:
            raise ValueError(f"Expected 1 file inside the ZIP, found {len(names)}: {names}")
        return zf.read(names[0])


def add_lineage(table: pa.Table, *, source_file: str, slot: datetime) -> pa.Table:
    n = table.num_rows
    ingested_at = datetime.now(UTC)
    ts_type = pa.timestamp("us", tz="UTC")
    return (
        table.append_column(META_SOURCE_FILE, pa.array([source_file] * n, pa.string()))
        .append_column(META_SLOT_TS, pa.array([to_utc(slot)] * n, ts_type))
        .append_column(META_INGESTED_AT, pa.array([ingested_at] * n, ts_type))
    )


def parse_file(
    feed: Feed, data: bytes, *, source_file: str, slot: datetime
) -> tuple[pa.Table, int]:
    table, invalid = feed.parse(read_payload(data))
    return add_lineage(table, source_file=source_file, slot=slot), invalid


# --------------------------------------------------------------------------- orchestration


Status = Literal["loaded", "skipped", "missing", "failed"]


@dataclass(frozen=True)
class IngestResult:
    feed: str
    slot: datetime
    status: Status
    rows: int = 0
    invalid_rows: int = 0
    path: str | None = None  # local path or s3:// URI


def ingest_slot(
    feed: Feed,
    slot: datetime,
    settings: Settings,
    *,
    overwrite: bool = False,
    expected_md5: str | None = None,
    session: requests.Session | None = None,
) -> IngestResult:
    slot = floor_to_slot(slot)
    key = bronze_key(feed, slot)
    if not overwrite and settings.lake.exists(key):
        return IngestResult(feed.name, slot, "skipped", path=settings.lake.location(key))
    return _load_slot(feed, slot, settings, expected_md5=expected_md5, session=session)


def _load_slot(
    feed: Feed,
    slot: datetime,
    settings: Settings,
    *,
    expected_md5: str | None = None,
    session: requests.Session | None = None,
) -> IngestResult:
    """Download, verify, parse and write one slot, whether or not it already exists."""
    url = remote_url(feed, slot, settings.gdelt_base_url)
    data = download(url, session or thread_session(), settings.http_timeout)
    if data is None:
        log.info("%s %s: no file on GDELT (404)", feed, slot_id(slot))
        return IngestResult(feed.name, slot, "missing")

    if expected_md5 and hashlib.md5(data).hexdigest() != expected_md5:
        raise ChecksumMismatchError(f"MD5 mismatch for {url}")

    table, invalid = parse_file(feed, data, source_file=url.rsplit("/", 1)[-1], slot=slot)
    if invalid:
        log.warning("%s: %d rows rejected (invalid column count)", url, invalid)
    key = bronze_key(feed, slot)
    settings.lake.write_parquet(table, key)
    log.info("%s %s → %d rows", feed, slot_id(slot), table.num_rows)
    return IngestResult(
        feed.name, slot, "loaded", table.num_rows, invalid, settings.lake.location(key)
    )


def ingest_slots(
    feed: Feed,
    slots: Iterable[datetime],
    settings: Settings,
    *,
    overwrite: bool = False,
) -> list[IngestResult]:
    # Newest first: if a long backfill is interrupted, what is already loaded is the most
    # valuable part (the map window covers the last few days).
    ordered = sorted(set(map(floor_to_slot, slots)), reverse=True)
    lake = settings.lake

    # One listing per day instead of one existence check per slot: on S3 every check is
    # a billed request, and a 15-minute run looks at six slots per feed.
    existing: set[str] = set()
    if not overwrite:
        for prefix in {partition_key(feed, slot) for slot in ordered}:
            existing.update(f"{prefix}/{name}" for name in lake.list_names(prefix))

    def ingest(slot: datetime) -> IngestResult:
        key = bronze_key(feed, slot)
        if key in existing:
            return IngestResult(feed.name, slot, "skipped", path=lake.location(key))
        # A network error costs only its own slot. Callers must check for "failed".
        try:
            return _load_slot(feed, slot, settings)
        except requests.RequestException as exc:
            log.warning("%s %s: download failed: %s", feed, slot_id(slot), exc)
            return IngestResult(feed.name, slot, "failed")

    with ThreadPoolExecutor(max_workers=settings.max_workers) as pool:
        return list(pool.map(ingest, ordered))


def ingest_window(
    feed: Feed, settings: Settings, *, start: datetime, end: datetime
) -> dict[str, int]:
    """Ingest a scheduled interval plus a margin of 1 hour before and 30 minutes after.

    Schedulers call this every 15 minutes: the Airflow DAG locally, a Lambda function in
    AWS. Existing slots are skipped, so the overlap is cheap and heals earlier failures.
    Raises :class:`IngestWindowError` so the scheduler retries or alerts.
    """
    results = ingest_slots(feed, iter_slots(start - WINDOW_BEFORE, end + WINDOW_AFTER), settings)
    summary = summarize(results)
    if summary["failed"]:
        # Slots already loaded are skipped on the retry.
        raise IngestWindowError(f"Some {feed} slots failed to download: {summary}")
    if summary["loaded"] + summary["skipped"] == 0:
        raise IngestWindowError(f"GDELT published no slot for {feed}: {summary}")
    return summary


def ingest_latest(feed: Feed, settings: Settings, *, overwrite: bool = False) -> IngestResult:
    remote = fetch_latest(feed, settings)
    return ingest_slot(feed, remote.slot, settings, overwrite=overwrite, expected_md5=remote.md5)


def ingest_file(feed: Feed, path: Path, settings: Settings) -> IngestResult:
    """Load a local file (ZIP or CSV). Useful for tests, CI and manual reprocessing."""
    slot = slot_from_filename(path.name)
    table, invalid = parse_file(feed, path.read_bytes(), source_file=path.name, slot=slot)
    key = bronze_key(feed, slot)
    settings.lake.write_parquet(table, key)
    return IngestResult(
        feed.name, slot, "loaded", table.num_rows, invalid, settings.lake.location(key)
    )


def summarize(results: list[IngestResult]) -> dict[str, int]:
    summary = {"loaded": 0, "skipped": 0, "missing": 0, "failed": 0, "rows": 0, "invalid_rows": 0}
    for r in results:
        summary[r.status] += 1
        summary["rows"] += r.rows
        summary["invalid_rows"] += r.invalid_rows
    return summary
