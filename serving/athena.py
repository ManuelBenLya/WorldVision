"""Serving export on AWS: the marts unloaded from Athena to the S3 lake (ADR-0006).

The same contract as ``serving/export.py`` (ADR-0004): readers never see half of a
snapshot. Each run unloads every table to a new prefix, ``serving/runs/<run_id>/<name>/``
(UNLOAD needs an empty one), and only then rewrites ``serving/_manifest.json``, in one
PUT, to point at it. Readers go through the manifest, so they see the previous run or the
new one, never a mix.

Old runs are deleted by the export itself, not by an S3 lifecycle rule: it keeps the last
``KEEP_RUNS``, so a reader that fetched the previous manifest can still finish, and the
snapshot the manifest names survives even if the pipeline stops for days.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pyarrow.dataset as ds

from ingestion.settings import Settings
from serving.export import MANIFEST, SERVING_TABLES

log = logging.getLogger(__name__)

SERVING_PREFIX = "serving"
RUNS_DIR = "runs"
KEEP_RUNS = 3


class AthenaQueryError(RuntimeError):
    pass


@dataclass
class Athena:
    """Runs SQL in the WorldVision workgroup, which decides where results go."""

    work_group: str
    client: Any  # boto3 Athena client

    def run(self, sql: str) -> dict:
        """Run a statement, wait for it and return its execution details."""
        query_id = self.client.start_query_execution(QueryString=sql, WorkGroup=self.work_group)[
            "QueryExecutionId"
        ]
        delay = 0.25
        while True:
            execution = self.client.get_query_execution(QueryExecutionId=query_id)
            execution = execution["QueryExecution"]
            state = execution["Status"]["State"]
            if state == "SUCCEEDED":
                scanned = execution.get("Statistics", {}).get("DataScannedInBytes", 0)
                log.info("athena %s: %.1f MB scanned | %s", query_id, scanned / 1e6, sql[:80])
                return execution
            if state in ("FAILED", "CANCELLED"):
                reason = execution["Status"].get("StateChangeReason", "")
                raise AthenaQueryError(f"{state}: {reason}\n{sql}")
            time.sleep(delay)
            delay = min(delay * 2, 2.0)

    def scalar(self, sql: str) -> str | None:
        """The first column of the first row, as Athena returns it (a string)."""
        query_id = self.run(sql)["QueryExecutionId"]
        rows = self.client.get_query_results(QueryExecutionId=query_id, MaxResults=2)
        rows = rows["ResultSet"]["Rows"]
        # The first row holds the column names.
        return rows[1]["Data"][0].get("VarCharValue") if len(rows) > 1 else None


def unload_select_list(glue: Any, database: str, table: str) -> str:
    """Select list for UNLOAD, which only writes timestamps with millisecond precision."""
    columns = glue.get_table(DatabaseName=database, Name=table)["Table"]["StorageDescriptor"]
    names = []
    for column in columns["Columns"]:
        quoted = f'"{column["Name"]}"'
        if column["Type"].startswith("timestamp"):
            quoted = f"cast({quoted} as timestamp(3)) as {quoted}"
        names.append(quoted)
    return ", ".join(names)


def new_run_id(now: datetime | None = None) -> str:
    """Sortable run name: lexicographic order is chronological order."""
    return (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")


def export_marts_athena(
    settings: Settings, *, athena: Athena | None = None, glue: Any = None
) -> dict:
    """Unload the serving marts to a new run prefix, switch the manifest, prune old runs."""
    if athena is None or glue is None:
        import boto3

        athena = athena or Athena(settings.athena_workgroup, boto3.client("athena"))
        glue = glue or boto3.client("glue")
    lake = settings.lake
    run_id = new_run_id()
    run_dir = f"{SERVING_PREFIX}/{RUNS_DIR}/{run_id}"

    rows, tables = {}, {}
    for name, relation in SERVING_TABLES.items():
        schema, table = relation.split(".")
        schema = f"{settings.schema_prefix}{schema}"
        key = f"{run_dir}/{name}/"
        select = unload_select_list(glue, schema, table)
        athena.run(
            f'unload (select {select} from "{schema}"."{table}") '
            f"to '{lake.location(key)}' with (format = 'PARQUET', compression = 'ZSTD')"
        )
        # Parquet footers only: cheaper than a count(*) query.
        rows[name] = ds.dataset(lake.path(key), filesystem=lake.fs, format="parquet").count_rows()
        tables[name] = f"{RUNS_DIR}/{run_id}/{name}/"

    fct_events = f'"{settings.schema_prefix}marts"."fct_events"'
    # The recent partitions hold the answer and cost a fraction of a full scan.
    data_until = athena.scalar(
        f"select max(date_added) from {fct_events} "
        "where date_added_day >= current_date - interval '2' day"
    ) or athena.scalar(f"select max(date_added) from {fct_events}")
    manifest = {
        "run_id": run_id,
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "data_until_utc": datetime.fromisoformat(data_until).isoformat() if data_until else None,
        "rows": rows,
        # Relative to the serving prefix.
        "tables": tables,
    }
    lake.write_bytes(
        json.dumps(manifest, indent=2).encode(),
        f"{SERVING_PREFIX}/{MANIFEST}",
        content_type="application/json",
    )
    prune_runs(settings, keep=KEEP_RUNS, current=run_id)
    return manifest


def prune_runs(settings: Settings, *, keep: int, current: str) -> list[str]:
    """Delete all but the newest ``keep`` runs, never the current one."""
    lake = settings.lake
    runs = lake.list_dirs(f"{SERVING_PREFIX}/{RUNS_DIR}")
    old = [run for run in runs[:-keep] if run != current]
    for run in old:
        lake.delete_dir(f"{SERVING_PREFIX}/{RUNS_DIR}/{run}")
    if old:
        log.info("Deleted %d old serving runs, up to %s", len(old), old[-1])
    return old
