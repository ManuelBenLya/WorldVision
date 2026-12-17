"""Export the serving tables from DuckDB to ``data/serving`` (ADR-0004).

DuckDB allows a single writer: if readers opened the warehouse they would collide with
Airflow's ``dbt build`` every 15 minutes. Instead, each build publishes a run of Parquet
files and then switches ``_manifest.json`` to it, following the serving contract that the
Athena export shares (``serving/contract.py``). Readers never block the writer nor see
half of a run.
"""

from __future__ import annotations

from pathlib import Path

from ingestion.lake import open_lake
from ingestion.settings import Settings
from serving.contract import (
    ASK_PREFIX,
    ASK_TABLES,
    KEEP_RUNS,
    MANIFEST,
    RUNS_DIR,
    SERVING_TABLES,
    ServingTable,
    build_manifest,
    describe_table,
    join,
    new_run_id,
    prune_runs,
    write_manifest,
)

__all__ = ["MANIFEST", "SERVING_TABLES", "ask_dir", "export_marts", "serving_dir"]


def serving_dir(settings: Settings) -> Path:
    return settings.data_dir / "serving"


def ask_dir(settings: Settings) -> Path:
    """The news chat's stories, next to ``serving``: ``data/ask``."""
    return settings.data_dir / ASK_PREFIX


def export_marts(settings: Settings) -> dict:
    """Export the serving tables to ``data/serving`` and the news chat's stories to
    ``data/ask``. Returns the serving manifest."""
    import duckdb  # here, not at the top: the AWS image (serving/athena.py) has no DuckDB

    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    try:
        [(data_until,)] = con.sql("select max(date_added) from marts.fct_events").fetchall()
        until = data_until.isoformat() if data_until else None
        run_id = new_run_id()
        manifest = _export(con, serving_dir(settings), SERVING_TABLES, run_id, until)
        _export(con, ask_dir(settings), ASK_TABLES, run_id, until)
    finally:
        con.close()
    # Single-file snapshots of the first manifest version.
    for legacy in serving_dir(settings).glob("*.parquet"):
        legacy.unlink()
    return manifest


def _export(
    con, out_dir: Path, tables: dict[str, ServingTable], run_id: str, data_until: str | None
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    lake = open_lake(str(out_dir))
    described = {}
    for name, table in tables.items():
        key = join(RUNS_DIR, run_id, name)
        target = Path(lake.path(key))
        options = "format parquet, compression zstd"
        if table.partition_by:
            # One folder per value, without the column in the files (as UNLOAD does).
            options += f", partition_by ({table.partition_by})"
            target.parent.mkdir(parents=True, exist_ok=True)
        else:
            target.mkdir(parents=True)
            target = target / "data_0.parquet"
        con.execute(f"copy (select * from {table.relation}) to '{target}' ({options})")
        described[name] = describe_table(lake, "", key, table)
    manifest = build_manifest(run_id, data_until, described)
    write_manifest(lake, "", manifest)
    prune_runs(lake, "", keep=KEEP_RUNS, current=run_id)
    return manifest
