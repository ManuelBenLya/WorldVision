import json
from datetime import UTC, datetime

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from conftest import FIXTURES

from ingestion.gdelt import core
from ingestion.gdelt.gkg import GKG, GKG_KEPT_COLUMNS
from serving.contract import ASK_TABLES
from serving.export import MANIFEST, SERVING_TABLES, ask_dir, export_marts, serving_dir

SLOT = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)
GKG_FIXTURE = FIXTURES / "20261201210000.gkg.csv"


def test_parse_gkg_projects_columns_and_keeps_text():
    table, invalid = core.parse_file(GKG, GKG_FIXTURE.read_bytes(), source_file="x", slot=SLOT)
    assert invalid == 0
    assert table.num_rows == 13
    assert table.column_names == [*GKG_KEPT_COLUMNS, *core.META_COLUMNS]
    for name in GKG_KEPT_COLUMNS:
        assert table.schema.field(name).type == pa.string()
    first = table.slice(0, 1).to_pylist()[0]
    assert first["DocumentIdentifier"].startswith("http")
    assert "<PAGE_TITLE>" in first["Extras"]


def test_parse_gkg_tolerates_invalid_utf8():
    payload = GKG_FIXTURE.read_bytes().replace(b"<PAGE_TITLE>", b"<PAGE_TITLE>\xff\xfe", 1)
    table, _ = core.parse_file(GKG, payload, source_file="x", slot=SLOT)
    assert table.num_rows == 13
    assert "�" in table.column("Extras")[0].as_py()


def _fake_warehouse(settings, *, latest="2026-12-01 21:00"):
    settings.warehouse_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(settings.warehouse_path))
    con.execute("create schema if not exists marts")
    for table in [*SERVING_TABLES.values(), *ASK_TABLES.values()]:
        partition = f", 'p' || (range % 2) as {table.partition_by}" if table.partition_by else ""
        con.execute(
            f"create or replace table {table.relation} as "
            f"select range as x{partition} from range(3)"
        )
    con.execute(
        f"create or replace table marts.fct_events as select timestamp '{latest}' as date_added"
    )
    con.close()


def test_export_writes_a_run_and_a_manifest_listing_its_files(settings):
    _fake_warehouse(settings)
    out = serving_dir(settings)
    out.mkdir(parents=True)
    (out / "map_stories.parquet").write_bytes(b"first manifest version")

    manifest = export_marts(settings)

    assert json.loads((out / MANIFEST).read_text()) == manifest
    assert manifest["version"] == 2
    assert manifest["data_until_utc"] == "2026-12-01T21:00:00"
    for name, table in SERVING_TABLES.items():
        entry = manifest["tables"][name]
        assert entry["rows"] == 3
        assert entry["partition_by"] == table.partition_by
        paths = [out / file["path"] for file in entry["files"]]
        assert all(path.is_relative_to(out / "runs" / manifest["run_id"] / name) for path in paths)
        assert sum(pq.read_table(path).num_rows for path in paths) == 3
        if table.partition_by:
            assert [file["partition"] for file in entry["files"]] == ["p0", "p1"]
            # The partition lives in the folder name, not in the files.
            assert table.partition_by not in pq.read_schema(paths[0]).names
    assert not list(out.glob("*.parquet"))
    assert not list(out.rglob(".*.tmp"))
    # The news chat's stories: the same run, next to serving/, under the same contract.
    ask = json.loads((ask_dir(settings) / MANIFEST).read_text())
    assert ask["run_id"] == manifest["run_id"]
    assert ask["tables"]["stories"]["rows"] == 3
    assert "stories" not in manifest["tables"]


def test_export_keeps_the_last_three_runs(settings, monkeypatch):
    from serving import export

    _fake_warehouse(settings)
    run_ids = iter(f"20261211T1{i}0000Z" for i in range(5))
    monkeypatch.setattr(export, "new_run_id", lambda: next(run_ids))

    for _ in range(5):
        manifest = export_marts(settings)

    runs = sorted(path.name for path in (serving_dir(settings) / "runs").iterdir())
    assert runs == ["20261211T120000Z", "20261211T130000Z", "20261211T140000Z"]
    assert manifest["run_id"] == runs[-1]
