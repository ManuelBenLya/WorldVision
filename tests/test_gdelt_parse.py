from datetime import UTC, datetime

import pyarrow as pa
import pytest
from conftest import SAMPLE_VALID_ROWS

from ingestion.gdelt import core
from ingestion.gdelt.core import META_INGESTED_AT, META_SLOT_TS, META_SOURCE_FILE
from ingestion.gdelt.events import EVENTS
from ingestion.gdelt.schema import EVENT_COLUMNS

SLOT = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)


@pytest.mark.parametrize("payload_fixture", ["sample_zip_bytes", "sample_csv_bytes"])
def test_parse_export_accepts_zip_and_csv(payload_fixture, request):
    data = request.getfixturevalue(payload_fixture)
    table, invalid = core.parse_file(EVENTS, data, source_file="f.export.CSV.zip", slot=SLOT)
    assert table.num_rows == SAMPLE_VALID_ROWS
    assert invalid == 1  # the malformed row is rejected and counted


def test_parse_export_schema_is_raw_strings_plus_lineage(sample_zip_bytes):
    table, _ = core.parse_file(EVENTS, sample_zip_bytes, source_file="f.zip", slot=SLOT)
    assert table.column_names == [*EVENT_COLUMNS, META_SOURCE_FILE, META_SLOT_TS, META_INGESTED_AT]
    for name in EVENT_COLUMNS:
        assert table.schema.field(name).type == pa.string(), name
    assert table.schema.field(META_SLOT_TS).type == pa.timestamp("us", tz="UTC")
    assert set(table.column(META_SOURCE_FILE).to_pylist()) == {"f.zip"}
    assert set(table.column(META_SLOT_TS).to_pylist()) == {SLOT}


def test_parse_export_empty_fields_become_null(sample_zip_bytes):
    table, _ = core.parse_file(EVENTS, sample_zip_bytes, source_file="f.zip", slot=SLOT)
    first = table.slice(0, 1).to_pylist()[0]
    assert first["GLOBALEVENTID"] == "1335938076"
    assert first["Actor2Code"] is None  # empty in the source
    assert first["DATEADDED"] == "20261201210000"


def test_parse_export_rejects_multi_file_zip():
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("a.csv", "x")
        zf.writestr("b.csv", "y")
    with pytest.raises(ValueError, match="Expected 1 file"):
        core.parse_file(EVENTS, buf.getvalue(), source_file="x", slot=SLOT)


def test_parse_lastupdate_normalizes_to_https():
    text = (
        "107602 4073742b2d0d0be668714b7f54f0efc4 "
        "http://data.gdeltproject.org/gdeltv2/20261201210000.export.CSV.zip\n"
        "153669 143e156298c5b0f676f1865ebec86e22 "
        "http://data.gdeltproject.org/gdeltv2/20261201210000.mentions.CSV.zip\n"
        "\n"
    )
    files = core.parse_lastupdate(text)
    assert len(files) == 2
    export = files[0]
    assert export.url.startswith("https://")
    assert export.size == 107602
    assert export.md5 == "4073742b2d0d0be668714b7f54f0efc4"
    assert export.slot == SLOT
