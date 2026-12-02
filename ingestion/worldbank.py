"""World Bank Indicators API (open, no key, CC BY 4.0).

Bronze layout: ``bronze/worldbank_indicators/snapshot=YYYY-MM-DD/<indicator>.parquet``.
Each fetch stores the whole series of an indicator, because the World Bank revises past
years. Re-running on the same day overwrites the same file; earlier snapshots are kept.
As in the GDELT bronze, every source value is stored as text (ADR-0002).
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import requests

from ingestion.gdelt.core import write_parquet_atomic
from ingestion.http import build_session
from ingestion.settings import Settings

log = logging.getLogger(__name__)

TABLE = "worldbank_indicators"
# Population (per-capita normalization) and WGI Political Stability (ADR-0005).
INDICATORS = ("SP.POP.TOTL", "GOV_WGI_PV.EST")
PAGE_SIZE = 20000
COLUMNS = ("indicator_id", "country_iso3", "country_name", "year", "value")


class WorldBankError(RuntimeError):
    """The API answered with an error payload or an unexpected shape."""


def _get_all(session: requests.Session, url: str, timeout: float) -> list[dict]:
    """Follow the pagination of a v2 endpoint: ``[metadata, rows]``."""
    rows: list[dict] = []
    page = pages = 1
    while page <= pages:
        resp = session.get(
            url, params={"format": "json", "per_page": PAGE_SIZE, "page": page}, timeout=timeout
        )
        resp.raise_for_status()
        body = resp.json()
        # Errors come back as HTTP 200 with [{"message": [...]}].
        if not isinstance(body, list) or len(body) != 2:
            raise WorldBankError(f"Unexpected response from {url}: {str(body)[:200]}")
        meta, data = body
        pages = int(meta["pages"])
        rows.extend(data or [])
        page += 1
    return rows


def fetch_country_codes(session: requests.Session, settings: Settings) -> set[str]:
    """ISO-3 codes of real countries. Regional aggregates have ``region.id == "NA"``."""
    url = f"{settings.worldbank_base_url.rstrip('/')}/country"
    return {
        c["id"] for c in _get_all(session, url, settings.http_timeout) if c["region"]["id"] != "NA"
    }


def parse_rows(rows: list[dict], countries: set[str]) -> pa.Table:
    """Keep countries only, and drop years without a value."""
    kept = [
        {
            "indicator_id": r["indicator"]["id"],
            "country_iso3": r["countryiso3code"],
            "country_name": r["country"]["value"],
            "year": r["date"],
            "value": str(r["value"]),
        }
        for r in rows
        if r["countryiso3code"] in countries and r["value"] is not None
    ]
    return pa.Table.from_pylist(kept, schema=pa.schema([(c, pa.string()) for c in COLUMNS]))


def snapshot_path(lake_dir: Path, indicator: str, snapshot: datetime) -> Path:
    return lake_dir / "bronze" / TABLE / f"snapshot={snapshot:%Y-%m-%d}" / f"{indicator}.parquet"


def load_file(path: Path, settings: Settings) -> int:
    """Load rows saved in the API's shape into bronze. Used by tests and CI."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    now = datetime.now(UTC)
    table = _with_lineage(parse_rows(rows, {r["countryiso3code"] for r in rows}), now)
    write_parquet_atomic(table, snapshot_path(settings.lake_dir, path.stem, now))
    return table.num_rows


def _with_lineage(table: pa.Table, ingested_at: datetime) -> pa.Table:
    return table.append_column(
        "_ingested_at",
        pa.array([ingested_at] * table.num_rows, pa.timestamp("us", tz="UTC")),
    )


def fetch_indicators(
    settings: Settings,
    indicators: tuple[str, ...] = INDICATORS,
    *,
    session: requests.Session | None = None,
) -> dict[str, int]:
    """Download each indicator for every country. Return the rows written per indicator."""
    session = session or build_session()
    now = datetime.now(UTC)
    countries = fetch_country_codes(session, settings)
    written = {}
    for indicator in indicators:
        url = f"{settings.worldbank_base_url.rstrip('/')}/country/all/indicator/{indicator}"
        table = parse_rows(_get_all(session, url, settings.http_timeout), countries)
        if table.num_rows == 0:
            raise WorldBankError(f"No country rows for {indicator}: nothing written")
        table = _with_lineage(table, now)
        write_parquet_atomic(table, snapshot_path(settings.lake_dir, indicator, now))
        log.info("worldbank %s → %d rows", indicator, table.num_rows)
        written[indicator] = table.num_rows
    return written
