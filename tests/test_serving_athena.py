"""Serving export on AWS: UNLOAD every mart to a new run, switch the manifest, prune."""

import json
import re

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from serving import athena as serving_athena
from serving.export import SERVING_TABLES

COLUMNS = [
    {"Name": "story_id", "Type": "string"},
    {"Name": "date_added", "Type": "timestamp(6)"},
    {"Name": "importance", "Type": "double"},
]


class FakeGlue:
    def get_table(self, DatabaseName, Name):
        return {"Table": {"StorageDescriptor": {"Columns": COLUMNS}}}


class FakeAthena:
    """Writes one small Parquet file where UNLOAD would, and remembers every statement."""

    def __init__(self, lake):
        self.lake = lake
        self.statements = []

    def run(self, sql):
        self.statements.append(sql)
        target = re.search(r"to '([^']+)'", sql).group(1).removeprefix("s3://")
        if self.lake.is_local:
            self.lake.fs.create_dir(target)
        pq.write_table(
            pa.table({"story_id": ["a", "b"]}), f"{target}part-0", filesystem=self.lake.fs
        )
        return {"QueryExecutionId": "q"}

    def scalar(self, sql):
        self.statements.append(sql)
        return "2026-12-09 15:15:00.000"


def read_manifest(lake):
    with lake.fs.open_input_stream(lake.path("serving/_manifest.json")) as stream:
        return json.loads(stream.read())


def test_unload_select_list_keeps_millisecond_timestamps():
    select = serving_athena.unload_select_list(FakeGlue(), "marts", "mart_map_stories")
    assert select == (
        '"story_id", cast("date_added" as timestamp(3)) as "date_added", "importance"'
    )


def test_export_unloads_every_table_then_points_the_manifest_at_the_run(lake_settings):
    lake = lake_settings.lake
    fake = FakeAthena(lake)

    manifest = serving_athena.export_marts_athena(lake_settings, athena=fake, glue=FakeGlue())

    run = manifest["run_id"]
    assert read_manifest(lake) == manifest
    assert manifest["data_until_utc"] == "2026-12-09T15:15:00"
    assert manifest["rows"] == dict.fromkeys(SERVING_TABLES, 2)
    assert manifest["tables"] == {name: f"runs/{run}/{name}/" for name in SERVING_TABLES}
    unloads = [sql for sql in fake.statements if sql.startswith("unload")]
    assert len(unloads) == len(SERVING_TABLES)
    assert '"marts"."mart_map_stories"' in unloads[0]
    assert 'cast("date_added" as timestamp(3))' in unloads[0]
    assert f"/serving/runs/{run}/map_stories/'" in unloads[0]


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
