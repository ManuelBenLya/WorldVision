"""The serving contract: what the pipeline publishes for readers, and how (ADR-0004, ADR-0007).

Both exports follow it, ``serving/export.py`` from DuckDB and ``serving/athena.py`` from
Athena, so the web app reads a laptop's ``data/serving`` and the S3 ``serving/`` prefix
alike:

- every run writes each table under ``runs/<run_id>/<name>/``, split into
  ``<column>=<value>/`` folders when the table is partitioned, and never changes it again;
- only then is ``_manifest.json`` replaced, in one step (a rename, or a single S3 PUT). It
  names the run and lists every file with its row count and partition: readers never see
  half of a run, and a browser, which cannot list a bucket, knows exactly what to fetch;
- the last ``KEEP_RUNS`` runs stay, so a reader holding the previous manifest can finish.

The news chat's stories follow the same contract under ``ask/`` (``ASK_TABLES``), next to
``serving/``: private, read by the chat's function only.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pyarrow.dataset as ds
import pyarrow.fs as pafs

from ingestion.lake import Lake

log = logging.getLogger(__name__)

MANIFEST = "_manifest.json"
MANIFEST_VERSION = 2
RUNS_DIR = "runs"
KEEP_RUNS = 3


@dataclass(frozen=True)
class ServingTable:
    relation: str  # schema.table in the warehouse, before any schema prefix
    partition_by: str | None = None  # the relation's last column


# name in the serving layer → what it exports
SERVING_TABLES: dict[str, ServingTable] = {
    "map_points": ServingTable("marts.srv_map_points", partition_by="day"),
    "story_details": ServingTable("marts.srv_story_details", partition_by="shard"),
    "story_events": ServingTable("marts.srv_story_events", partition_by="shard"),
    "story_headlines": ServingTable("marts.srv_story_headlines", partition_by="shard"),
    "country_top_stories": ServingTable("marts.srv_country_top_stories"),
    "country_daily_news": ServingTable("marts.srv_country_daily_news"),
    "countries": ServingTable("marts.dim_country"),
    "country_instability": ServingTable("marts.mart_country_instability"),
    "country_violence_risk": ServingTable("marts.mart_country_violence_risk"),
    "country_violence_articles": ServingTable("marts.mart_country_violence_articles"),
}

# The news chat's stories (ADR-0014): the same contract under a private prefix, which
# CloudFront does not serve. Only the chat's function reads it.
ASK_PREFIX = "ask"
ASK_TABLES: dict[str, ServingTable] = {
    "stories": ServingTable("marts.srv_ask_stories"),
}


def new_run_id(now: datetime | None = None) -> str:
    """Sortable run name: lexicographic order is chronological order."""
    return (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")


def join(*parts: str) -> str:
    """A key from its parts, skipping empty ones: join("", "runs") == "runs"."""
    return "/".join(part.strip("/") for part in parts if part.strip("/"))


def _sort_key(entry: dict) -> tuple:
    value = entry.get("partition")
    # Shards are numbers: 2 before 10.
    return (isinstance(value, str), value if value is not None else "", entry["path"])


def describe_table(lake: Lake, prefix: str, key: str, table: ServingTable) -> dict[str, Any]:
    """The manifest entry of a table just written under ``key``: its files and rows.

    Row counts come from the Parquet footers, without reading any data. A table with no
    rows may have no files at all (Athena's UNLOAD and partitioned copies write none).
    """
    files: list[dict[str, Any]] = []
    if lake.fs.get_file_info(lake.path(key)).type == pafs.FileType.Directory:
        dataset = ds.dataset(
            lake.path(key),
            filesystem=lake.fs,
            format="parquet",
            partitioning="hive" if table.partition_by else None,
        )
        root = lake.path(prefix).rstrip("/") + "/"
        for fragment in dataset.get_fragments():
            entry: dict[str, Any] = {
                "path": fragment.path.removeprefix(root),
                "rows": fragment.count_rows(),
            }
            if table.partition_by:
                keys = ds.get_partition_keys(fragment.partition_expression)
                entry["partition"] = keys[table.partition_by]
            files.append(entry)
    files.sort(key=_sort_key)
    return {
        "rows": sum(entry["rows"] for entry in files),
        "partition_by": table.partition_by,
        "files": files,
    }


def build_manifest(run_id: str, data_until: str | None, tables: dict[str, dict]) -> dict:
    return {
        "version": MANIFEST_VERSION,
        "run_id": run_id,
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "data_until_utc": datetime.fromisoformat(data_until).isoformat() if data_until else None,
        # Paths are relative to the folder that holds the manifest.
        "tables": tables,
    }


def write_manifest(lake: Lake, prefix: str, manifest: dict) -> None:
    lake.write_bytes(
        json.dumps(manifest, indent=2).encode(),
        join(prefix, MANIFEST),
        content_type="application/json",
    )


def summary(manifest: dict) -> dict:
    """The manifest without its file lists, for logs and command output."""
    return {
        "run_id": manifest["run_id"],
        "data_until_utc": manifest["data_until_utc"],
        "rows": {name: table["rows"] for name, table in manifest["tables"].items()},
    }


def prune_runs(lake: Lake, prefix: str, *, keep: int, current: str) -> list[str]:
    """Delete all but the newest ``keep`` runs, never the current one."""
    runs_key = join(prefix, RUNS_DIR)
    runs = lake.list_dirs(runs_key)
    old = [run for run in runs[:-keep] if run != current]
    for run in old:
        lake.delete_dir(join(runs_key, run))
    if old:
        log.info("Deleted %d old serving runs, up to %s", len(old), old[-1])
    return old
