"""Export the marts used by the dashboard to ``data/serving/*.parquet``.

DuckDB allows a single writer: if Streamlit read the warehouse directly it would collide
with Airflow's ``dbt build`` every 15 minutes. Instead, Parquet snapshots are published
atomically after each build. Readers never block the writer nor see half-written files.
See ADR-0004.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from ingestion.lake import write_parquet_atomic
from ingestion.settings import Settings

# name in data/serving → warehouse relation
SERVING_TABLES: dict[str, str] = {
    "map_stories": "marts.mart_map_stories",
    "map_story_events": "marts.mart_map_story_events",
    "country_daily": "marts.agg_country_daily_events",
    "countries": "marts.dim_country",
    "country_instability": "marts.mart_country_instability",
}
MANIFEST = "_manifest.json"


def serving_dir(settings: Settings) -> Path:
    return settings.data_dir / "serving"


def export_marts(settings: Settings) -> dict:
    import duckdb  # here, not at the top: the AWS image (serving/athena.py) has no DuckDB

    out_dir = serving_dir(settings)
    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    try:
        rows = {}
        for name, relation in SERVING_TABLES.items():
            table = con.sql(f"select * from {relation}").to_arrow_table()
            write_parquet_atomic(table, out_dir / f"{name}.parquet")
            rows[name] = table.num_rows
        [(data_until,)] = con.sql("select max(date_added) from marts.fct_events").fetchall()
    finally:
        con.close()

    manifest = {
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "data_until_utc": data_until.isoformat() if data_until else None,
        "rows": rows,
    }
    tmp = out_dir / f".{MANIFEST}.tmp"
    tmp.write_text(json.dumps(manifest, indent=2))
    os.replace(tmp, out_dir / MANIFEST)
    return manifest
