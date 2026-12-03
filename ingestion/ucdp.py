"""UCDP Georeferenced Event Dataset, final and candidate releases (CC BY 4.0).

Uses the public download files, which need no token (the token only applies to the API).

Bronze layout: ``bronze/ucdp_ged/release=<version>/events.parquet``. A published release
does not change, so existing files are skipped. Values are stored as text (ADR-0002); the
long free-text and geometry columns are left out, as with GKG.
"""

from __future__ import annotations

import io
import logging
import re
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as pacsv
import requests

from ingestion.gdelt.core import write_parquet_atomic
from ingestion.http import build_session
from ingestion.settings import Settings

log = logging.getLogger(__name__)

TABLE = "ucdp_ged"
COLUMNS = (
    "id",
    "year",
    "code_status",
    "type_of_violence",
    "conflict_name",
    "dyad_name",
    "side_a",
    "side_b",
    "where_prec",
    "latitude",
    "longitude",
    "country",
    "country_id",
    "event_clarity",
    "date_prec",
    "date_start",
    "date_end",
    "deaths_a",
    "deaths_b",
    "deaths_civilians",
    "deaths_unknown",
    "best",
    "high",
    "low",
)

# File names on the download page. ``ged261`` is version 26.1 and covers up to 2025;
# ``v26_01_26_09`` covers January to September 2026; ``v26_0_10`` is October 2026.
FINAL = re.compile(r"ged/ged(\d{2})(\d)-csv\.zip")
QUARTERLY = re.compile(r"candidateged/GEDEvent_v(\d{2})_01_\d{2}_(\d{2})\.csv")
MONTHLY = re.compile(r"candidateged/GEDEvent_v(\d{2})_0_(\d{1,2})\.csv")


class UcdpError(RuntimeError):
    """The download page or a release file does not have the expected shape."""


@dataclass(frozen=True)
class Release:
    version: str
    kind: str  # final | quarterly | monthly
    order: int  # newer releases of the same kind have a higher value
    path: str  # relative to the download page


def parse_release(path: str) -> Release | None:
    """Identify a release from its file path, or None if it is not one."""
    if m := FINAL.search(path):
        yy, minor = m.groups()
        return Release(f"{yy}.{minor}", "final", int(yy) * 100 + int(minor), m[0])
    if m := QUARTERLY.search(path):
        yy, month = m.groups()
        return Release(f"{yy}.01.{yy}.{month}", "quarterly", int(yy) * 100 + int(month), m[0])
    if m := MONTHLY.search(path):
        yy, month = m.groups()
        return Release(f"{yy}.0.{int(month)}", "monthly", int(yy) * 100 + int(month), m[0])
    return None


def select_releases(page: str) -> list[Release]:
    """The newest final release, plus the candidate releases for the years after it.

    Final version ``YY.n`` covers events up to year 20YY-1, so candidates from ``YY`` on
    are needed. Only the longest quarterly file of each year is kept.
    """
    found = set()
    for pattern in (FINAL, QUARTERLY, MONTHLY):
        found.update(parse_release(m[0]) for m in pattern.finditer(page))
    finals = [r for r in found if r.kind == "final"]
    if not finals:
        raise UcdpError("No final GED release found on the download page")
    final = max(finals, key=lambda r: r.order)
    first_year = final.order // 100
    candidates = [r for r in found if r.kind != "final" and r.order // 100 >= first_year]
    quarterly: dict[int, Release] = {}
    for r in sorted(candidates, key=lambda r: r.order):
        if r.kind == "quarterly":
            quarterly[r.order // 100] = r
    monthly = sorted((r for r in candidates if r.kind == "monthly"), key=lambda r: r.order)
    return [final, *quarterly.values(), *monthly]


def parse_csv(content: bytes, filename: str) -> pa.Table:
    """Read a release file (CSV, or a ZIP holding one CSV) keeping COLUMNS as text."""
    if filename.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            content = archive.read(archive.namelist()[0])
    try:
        return pacsv.read_csv(
            io.BytesIO(content),
            parse_options=pacsv.ParseOptions(newlines_in_values=True),
            convert_options=pacsv.ConvertOptions(
                include_columns=list(COLUMNS),
                column_types={c: pa.string() for c in COLUMNS},
                strings_can_be_null=True,
                null_values=[""],
            ),
        )
    except (pa.ArrowInvalid, KeyError) as exc:
        raise UcdpError(f"Cannot read {filename}: {exc}") from exc


def release_path(lake_dir: Path, release: Release) -> Path:
    return lake_dir / "bronze" / TABLE / f"release={release.version}" / "events.parquet"


def _write(content: bytes, release: Release, settings: Settings) -> int:
    table = parse_csv(content, release.path)
    if table.num_rows == 0:
        raise UcdpError(f"No events in {release.path}: nothing written")
    lineage = {
        "_release": (release.version, pa.string()),
        "_release_kind": (release.kind, pa.string()),
        "_release_order": (release.order, pa.int32()),
        "_source_file": (release.path.rsplit("/", 1)[-1], pa.string()),
        "_ingested_at": (datetime.now(UTC), pa.timestamp("us", tz="UTC")),
    }
    for name, (value, dtype) in lineage.items():
        table = table.append_column(name, pa.array([value] * table.num_rows, dtype))
    write_parquet_atomic(table, release_path(settings.lake_dir, release))
    return table.num_rows


def load_file(path: Path, settings: Settings) -> int:
    """Load a local release file into bronze. Used by tests and CI."""
    release = parse_release(f"{'ged' if path.suffix == '.zip' else 'candidateged'}/{path.name}")
    if release is None:
        raise UcdpError(f"Not a UCDP release file name: {path.name}")
    return _write(path.read_bytes(), release, settings)


def fetch_releases(
    settings: Settings,
    *,
    overwrite: bool = False,
    session: requests.Session | None = None,
) -> dict[str, int | str]:
    """Download the releases missing from bronze. Return rows or "skipped" per version."""
    session = session or build_session()
    base = settings.ucdp_base_url.rstrip("/")
    page = session.get(f"{base}/", timeout=settings.http_timeout)
    page.raise_for_status()
    result: dict[str, int | str] = {}
    for release in select_releases(page.text):
        if not overwrite and release_path(settings.lake_dir, release).exists():
            result[release.version] = "skipped"
            continue
        resp = session.get(f"{base}/{release.path}", timeout=settings.http_timeout)
        resp.raise_for_status()
        result[release.version] = _write(resp.content, release, settings)
        log.info("ucdp %s (%s) → %s rows", release.version, release.kind, result[release.version])
    return result
