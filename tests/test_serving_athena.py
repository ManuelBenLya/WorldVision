"""Serving export on AWS: UNLOAD every mart to a new run, switch the manifest, prune."""

import json
import re

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from serving import athena as serving_athena
from serving.contract import ASK_TABLES, SERVING_TABLES

COLUMNS = [
    {"Name": "story_id", "Type": "string"},
    {"Name": "date_added", "Type": "timestamp(6)"},
    {"Name": "importance", "Type": "double"},
]


class FakeGlue:
    def get_table(self, DatabaseName, Name):
        return {"Table": {"StorageDescriptor": {"Columns": COLUMNS}}}


class FakeAthena:
    """Writes small Parquet files where UNLOAD would, and remembers every statement.

    A partitioned UNLOAD gets two partitions, 0 and 1, with one row each.
    """

    def __init__(self, lake):
        self.lake = lake
        self.statements = []

    def run(self, sql):
        self.statements.append(sql)
        target = re.search(r"to '([^']+)'", sql).group(1).removeprefix("s3://")
        partition = re.search(r"partitioned_by = ARRAY\['(\w+)'\]", sql)
        folders = [f"{target}{partition.group(1)}={i}/" for i in (0, 1)] if partition else [target]
        for folder in folders:
            if self.lake.is_local:
                self.lake.fs.create_dir(folder)
            rows = ["a"] if partition else ["a", "b"]
            pq.write_table(pa.table({"story_id": rows}), f"{folder}part-0", filesystem=self.lake.fs)
        return {"QueryExecutionId": "q"}

    def scalar(self, sql):
        self.statements.append(sql)
        return "2026-12-09 15:15:00.000"


def read_manifest(lake):
    with lake.fs.open_input_stream(lake.path("serving/_manifest.json")) as stream:
        return json.loads(stream.read())


def test_unload_select_list_keeps_millisecond_timestamps():
    select = serving_athena.unload_select_list(FakeGlue(), "marts", "srv_story_details")
    assert select == (
        '"story_id", cast("date_added" as timestamp(3)) as "date_added", "importance"'
    )


def test_unload_select_list_puts_the_partition_column_last():
    select = serving_athena.unload_select_list(FakeGlue(), "marts", "t", last="story_id")
    assert select.endswith(', "story_id"')


def test_export_unloads_every_table_then_points_the_manifest_at_the_run(lake_settings):
    lake = lake_settings.lake
    fake = FakeAthena(lake)

    manifest = serving_athena.export_marts_athena(lake_settings, athena=fake, glue=FakeGlue())

    run = manifest["run_id"]
    assert read_manifest(lake) == manifest
    assert manifest["version"] == 2
    assert manifest["data_until_utc"] == "2026-12-09T15:15:00"
    for name, table in SERVING_TABLES.items():
        entry = manifest["tables"][name]
        assert entry["rows"] == 2
        assert all(file["path"].startswith(f"runs/{run}/{name}/") for file in entry["files"])
        if table.partition_by:
            assert [file["partition"] for file in entry["files"]] == [0, 1]
    unloads = [sql for sql in fake.statements if sql.startswith("unload")]
    assert len(unloads) == len(SERVING_TABLES) + len(ASK_TABLES)
    # The news chat's stories: the same run under the private ask/ prefix.
    ask = json.loads(lake.read_bytes("ask/_manifest.json"))
    assert ask["run_id"] == run and ask["tables"]["stories"]["rows"] == 2
    assert any(f"/ask/runs/{run}/stories/'" in sql for sql in unloads)
    points = next(sql for sql in unloads if '"srv_map_points"' in sql)
    assert "partitioned_by = ARRAY['day']" in points
    assert f"/serving/runs/{run}/map_points/'" in points
    top = next(sql for sql in unloads if '"marts"."srv_country_top_stories"' in sql)
    assert 'cast("date_added" as timestamp(3))' in top
    assert "partitioned_by" not in top


def test_export_keeps_the_last_runs(lake_settings, monkeypatch):
    run_ids = iter(f"20261209T1{i}0000Z" for i in range(5))
    monkeypatch.setattr(serving_athena, "new_run_id", lambda: next(run_ids))
    lake = lake_settings.lake

    for _ in range(5):
        manifest = serving_athena.export_marts_athena(
            lake_settings, athena=FakeAthena(lake), glue=FakeGlue()
        )

    kept = lake.list_dirs("serving/runs")
    assert kept == ["20261209T120000Z", "20261209T130000Z", "20261209T140000Z"]
    assert manifest["run_id"] == kept[-1]


def test_schema_prefix_reaches_every_relation(settings):
    prefixed = settings.model_copy(update={"schema_prefix": "parity_"})
    fake = FakeAthena(prefixed.lake)

    serving_athena.export_marts_athena(prefixed, athena=fake, glue=FakeGlue())

    assert all('"parity_' in sql for sql in fake.statements)


@pytest.mark.parametrize("state", ["FAILED", "CANCELLED"])
def test_athena_raises_on_failed_queries(state):
    class Client:
        def start_query_execution(self, QueryString, WorkGroup):
            return {"QueryExecutionId": "q1"}

        def get_query_execution(self, QueryExecutionId):
            status = {"State": state, "StateChangeReason": "boom"}
            return {"QueryExecution": {"QueryExecutionId": "q1", "Status": status}}

    with pytest.raises(serving_athena.AthenaQueryError, match="boom"):
        serving_athena.Athena("worldvision", Client()).run("select 1")
