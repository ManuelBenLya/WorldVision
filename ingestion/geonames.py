"""GeoNames cities (CC BY 4.0): the gazetteer that finds the city a map headline names.

``cities1000.zip`` lists every place of at least 1,000 people, and the seats of
administrative divisions: about 170,000 cities, towns and districts, with their other
names (``alternatenames``). The LLM that reads each headline names the city where the
story happens (enrichment/headlines.py); dbt looks it up here, in the country the LLM
gave (``int_map__headline_places``).

Bronze layout: ``bronze/geonames_cities/month=<YYYY-MM>/cities1000.parquet``, one file per
month, every value as text (ADR-0002) plus the lineage columns. GeoNames updates the file
every day without versions: a month's file is written once and dbt reads the newest.
"""

from __future__ import annotations

import io
import logging
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as pacsv
import requests

from ingestion.http import build_session
from ingestion.settings import Settings

log = logging.getLogger(__name__)

TABLE = "geonames_cities"
FILE = "cities1000"
# The dump's columns, in order (https://download.geonames.org/export/dump/readme.txt).
FIELDS = (
    "geonameid",
    "name",
    "asciiname",
    "alternatenames",
    "latitude",
    "longitude",
    "feature_class",
    "feature_code",
    "country_code",
    "cc2",
    "admin1_code",
    "admin2_code",
    "admin3_code",
    "admin4_code",
    "population",
    "elevation",
    "dem",
    "timezone",
    "modification_date",
)
COLUMNS = (
    "geonameid",
    "name",
    "asciiname",
    "alternatenames",
    "latitude",
    "longitude",
    "feature_code",
    "country_code",
    "admin1_code",
    "population",
)
LINEAGE = {"_snapshot": "string", "_source_file": "string", "_ingested_at": "timestamp"}


class GeoNamesError(RuntimeError):
    """The download does not have the expected shape."""


def parse_cities(content: bytes) -> pa.Table:
    """Read the dump (tab-separated, no header, no quoting; or a ZIP holding it), keeping
    COLUMNS as text."""
    try:
        if content[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                content = archive.read(f"{FILE}.txt")
        table = pacsv.read_csv(
            io.BytesIO(content),
            read_options=pacsv.ReadOptions(column_names=list(FIELDS)),
            parse_options=pacsv.ParseOptions(delimiter="\t", quote_char=False),
            convert_options=pacsv.ConvertOptions(
                include_columns=list(COLUMNS),
                column_types={c: pa.string() for c in COLUMNS},
                strings_can_be_null=True,
                null_values=[""],
            ),
        )
    except (pa.ArrowInvalid, KeyError) as exc:
        raise GeoNamesError(f"Cannot read {FILE}: {exc}") from exc
    if table.num_rows == 0:
        raise GeoNamesError(f"No places in {FILE}")
    return table


def snapshot_key(month: str) -> str:
    return f"bronze/{TABLE}/month={month}/{FILE}.parquet"


def _write(content: bytes, month: str, settings: Settings) -> int:
    table = parse_cities(content)
    lineage = {
        "_snapshot": (month, pa.string()),
        "_source_file": (f"{FILE}.zip", pa.string()),
        "_ingested_at": (datetime.now(UTC), pa.timestamp("us", tz="UTC")),
    }
    for name, (value, dtype) in lineage.items():
        table = table.append_column(name, pa.array([value] * table.num_rows, dtype))
    settings.lake.write_parquet(table, snapshot_key(month))
    return table.num_rows


def load_file(path: Path, settings: Settings, month: str = "2026-12") -> int:
    """Load a local dump (``.txt`` or ``.zip``) into bronze. Used by tests and CI."""
    return _write(path.read_bytes(), month, settings)


def fetch_cities(
    settings: Settings,
    *,
    overwrite: bool = False,
    session: requests.Session | None = None,
    now: datetime | None = None,
) -> dict[str, int | str]:
    """Download this month's dump unless bronze has it. Returns rows, or "skipped"."""
    month = f"{now or datetime.now(UTC):%Y-%m}"
    if not overwrite and settings.lake.exists(snapshot_key(month)):
        return {month: "skipped"}
    session = session or build_session()
    resp = session.get(f"{settings.geonames_base_url.rstrip('/')}/{FILE}.zip", timeout=120)
    resp.raise_for_status()
    rows = _write(resp.content, month, settings)
    log.info("geonames %s → %s places", month, rows)
    return {month: rows}
