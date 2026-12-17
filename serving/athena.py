"""Serving export on AWS: the serving tables unloaded from Athena to the S3 lake (ADR-0006).

It follows the serving contract (``serving/contract.py``) under the lake's ``serving/``
prefix: each run unloads every table to a new prefix, ``serving/runs/<run_id>/<name>/``
(UNLOAD needs an empty one), and only then rewrites ``serving/_manifest.json``, in one
PUT, to point at it. The news chat's stories follow, the same way, under ``ask/``.

Old runs are deleted by the export itself, not by an S3 lifecycle rule: the snapshot the
manifest names survives even if the pipeline stops for days.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from ingestion.settings import Settings
from serving.contract import (
    ASK_PREFIX,
    ASK_TABLES,
    KEEP_RUNS,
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

log = logging.getLogger(__name__)

SERVING_PREFIX = "serving"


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

    def rows(self, sql: str) -> list[tuple[str | None, ...]]:
        """Every row of the result, as Athena returns it (strings), without the header."""
        query_id = self.run(sql)["QueryExecutionId"]
        pages = self.client.get_paginator("get_query_results").paginate(QueryExecutionId=query_id)
        rows = [
            tuple(cell.get("VarCharValue") for cell in row["Data"])
            for page in pages
            for row in page["ResultSet"]["Rows"]
        ]
        return rows[1:]  # the first row holds the column names

    def scalar(self, sql: str) -> str | None:
        """The first column of the first row, as Athena returns it (a string)."""
        query_id = self.run(sql)["QueryExecutionId"]
        rows = self.client.get_query_results(QueryExecutionId=query_id, MaxResults=2)
        rows = rows["ResultSet"]["Rows"]
        # The first row holds the column names.
        return rows[1]["Data"][0].get("VarCharValue") if len(rows) > 1 else None


def unload_select_list(glue: Any, database: str, table: str, *, last: str | None = None) -> str:
    """Select list for UNLOAD, which only writes timestamps with millisecond precision.

    ``last`` moves a column to the end: UNLOAD's partition columns must come last.
    """
    columns = glue.get_table(DatabaseName=database, Name=table)["Table"]["StorageDescriptor"]
    columns = sorted(columns["Columns"], key=lambda column: column["Name"] == last)
    names = []
    for column in columns:
        quoted = f'"{column["Name"]}"'
        if column["Type"].startswith("timestamp"):
            quoted = f"cast({quoted} as timestamp(3)) as {quoted}"
        names.append(quoted)
    return ", ".join(names)


def export_marts_athena(
    settings: Settings, *, athena: Athena | None = None, glue: Any = None
) -> dict:
    """Unload the serving tables to a new run prefix, switch the manifest, prune old runs;
    then the same for the news chat's stories under ``ask/``. Returns the serving
    manifest."""
    if athena is None or glue is None:
        import boto3

        athena = athena or Athena(settings.athena_workgroup, boto3.client("athena"))
        glue = glue or boto3.client("glue")

    fct_events = f'"{settings.schema_prefix}marts"."fct_events"'
    # The recent partitions hold the answer and cost a fraction of a full scan.
    data_until = athena.scalar(
        f"select max(date_added) from {fct_events} "
        "where date_added_day >= current_date - interval '2' day"
    ) or athena.scalar(f"select max(date_added) from {fct_events}")
    run_id = new_run_id()
    manifest = _export(settings, athena, glue, SERVING_PREFIX, SERVING_TABLES, run_id, data_until)
    _export(settings, athena, glue, ASK_PREFIX, ASK_TABLES, run_id, data_until)
    return manifest


def _export(
    settings: Settings,
    athena: Athena,
    glue: Any,
    prefix: str,
    tables: dict[str, ServingTable],
    run_id: str,
    data_until: str | None,
) -> dict:
    lake = settings.lake
    described = {}
    for name, table in tables.items():
        schema, relation = table.relation.split(".")
        schema = f"{settings.schema_prefix}{schema}"
        key = join(prefix, RUNS_DIR, run_id, name) + "/"
        select = unload_select_list(glue, schema, relation, last=table.partition_by)
        options = "format = 'PARQUET', compression = 'ZSTD'"
        if table.partition_by:
            options += f", partitioned_by = ARRAY['{table.partition_by}']"
        athena.run(
            f'unload (select {select} from "{schema}"."{relation}") '
            f"to '{lake.location(key)}' with ({options})"
        )
        described[name] = describe_table(lake, prefix, key, table)
    manifest = build_manifest(run_id, data_until, described)
    write_manifest(lake, prefix, manifest)
    prune_runs(lake, prefix, keep=KEEP_RUNS, current=run_id)
    return manifest
