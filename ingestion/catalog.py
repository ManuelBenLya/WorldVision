"""Bronze table definitions for the AWS Glue Data Catalog (ADR-0006).

Terraform declares the Glue tables from ``infra/terraform/platform/bronze_tables.json``,
which this module generates from the column lists the ingestion code writes:

    python -m ingestion.catalog > infra/terraform/platform/bronze_tables.json

(``make bronze-schema``). ``tests/test_catalog.py`` fails when the file is stale or when
it no longer matches the Parquet files ingestion produces.

Column names are lowercase because Glue stores them that way; Athena matches Parquet
columns by name without regard to case.
"""

from __future__ import annotations

import json
import sys

import pyarrow as pa

from enrichment import headlines, story_groups
from ingestion import geonames, ucdp, worldbank
from ingestion.gdelt.core import META_INGESTED_AT, META_SLOT_TS, META_SOURCE_FILE
from ingestion.gdelt.events import EVENTS
from ingestion.gdelt.gkg import GKG, GKG_KEPT_COLUMNS
from ingestion.gdelt.schema import EVENT_COLUMNS

# Arrow types written by ingestion → Glue (Hive) column types.
GLUE_TYPES = {
    pa.string(): "string",
    pa.int32(): "int",
    pa.timestamp("us", tz="UTC"): "timestamp",
    # Parquet names a list's items "element" (enrichment/story_groups.py: the vectors).
    pa.list_(pa.field("element", pa.float32())): "array<float>",
}

GDELT_LINEAGE = {
    META_SOURCE_FILE: "string",
    META_SLOT_TS: "timestamp",
    META_INGESTED_AT: "timestamp",
}


def _columns(text_columns: tuple[str, ...], lineage: dict[str, str]) -> list[dict[str, str]]:
    return [{"name": c.lower(), "type": "string"} for c in text_columns] + [
        {"name": name, "type": glue_type} for name, glue_type in lineage.items()
    ]


def bronze_tables() -> dict[str, dict]:
    """Glue table name → description, partitioning and columns.

    ``partitioned`` tables are written in ``date=`` folders (the 15-minute GDELT feeds, and
    the headline labels and story groups of each run): Terraform adds a ``slot_date``
    partition, resolved by partition projection. The other tables are small and
    unpartitioned; Athena reads every file under their folder.
    """
    return {
        EVENTS.name: {
            "description": "GDELT 2.0 events, one Parquet per 15-minute slot, all text",
            "partitioned": True,
            "columns": _columns(EVENT_COLUMNS, GDELT_LINEAGE),
        },
        GKG.name: {
            "description": "GDELT 2.1 GKG articles (11 of 27 columns), one Parquet per slot",
            "partitioned": True,
            "columns": _columns(GKG_KEPT_COLUMNS, GDELT_LINEAGE),
        },
        headlines.TABLE: {
            "description": "Map headline types and places (ADR-0011), one Parquet per run",
            "partitioned": True,
            "columns": _columns(headlines.COLUMNS, {headlines.INGESTED_AT: "timestamp"}),
        },
        story_groups.TABLE: {
            "description": "Map stories grouped by event (ADR-0012), one Parquet per run",
            "partitioned": True,
            "columns": _columns(
                story_groups.COLUMNS,
                {story_groups.EMBEDDING: "array<float>", story_groups.INGESTED_AT: "timestamp"},
            ),
        },
        worldbank.TABLE: {
            "description": "World Bank indicator snapshots, one Parquet per indicator and day",
            "partitioned": False,
            "columns": _columns(worldbank.COLUMNS, {"_ingested_at": "timestamp"}),
        },
        ucdp.TABLE: {
            "description": "UCDP GED final and candidate releases, one Parquet per release",
            "partitioned": False,
            "columns": _columns(
                ucdp.COLUMNS,
                {
                    "_release": "string",
                    "_release_kind": "string",
                    "_release_order": "int",
                    "_source_file": "string",
                    "_ingested_at": "timestamp",
                },
            ),
        },
        geonames.TABLE: {
            "description": "GeoNames cities of 1,000 people or more, one Parquet per month",
            "partitioned": False,
            "columns": _columns(geonames.COLUMNS, geonames.LINEAGE),
        },
    }


def render() -> str:
    return json.dumps(bronze_tables(), indent=2) + "\n"


if __name__ == "__main__":
    sys.stdout.write(render())
