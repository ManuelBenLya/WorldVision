from datetime import UTC, datetime

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from conftest import FIXTURES

from ingestion.gdelt import core
from ingestion.gdelt.gkg import GKG, GKG_KEPT_COLUMNS
from serving.export import MANIFEST, SERVING_TABLES, export_marts, serving_dir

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


def test_export_marts_writes_snapshots_and_manifest(settings):
    settings.warehouse_path.parent.mkdir(parents=True)
    con = duckdb.connect(str(settings.warehouse_path))
    con.execute("create schema marts")
    for relation in SERVING_TABLES.values():
        con.execute(f"create table {relation} as select 1 as x")
    con.execute(
        "create table marts.fct_events as select timestamp '2026-12-01 21:00' as date_added"
    )
    con.close()

    manifest = export_marts(settings)

    out = serving_dir(settings)
    for name in SERVING_TABLES:
        assert pq.read_table(out / f"{name}.parquet").num_rows == 1
    assert (out / MANIFEST).exists()
    assert manifest["data_until_utc"] == "2026-12-01T21:00:00"
    assert not list(out.glob(".*.tmp"))
