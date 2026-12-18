"""GeoNames cities into bronze (ingestion/geonames.py): the gazetteer of map headlines."""

import io
import zipfile
from datetime import UTC, datetime

import pyarrow.parquet as pq
import pytest
import responses
from conftest import FIXTURES

from ingestion import geonames

BASE = "https://geonames.test/export/dump"
FIXTURE = FIXTURES / "cities1000.txt"
NOW = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)


def _zipped(text: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("cities1000.txt", text)
    return buffer.getvalue()


@responses.activate
def test_fetch_writes_the_month_as_text_and_skips_it_after(settings):
    settings = settings.model_copy(update={"geonames_base_url": BASE})
    responses.get(f"{BASE}/cities1000.zip", body=_zipped(FIXTURE.read_bytes()))

    assert geonames.fetch_cities(settings, now=NOW) == {"2026-12": 13}
    assert geonames.fetch_cities(settings, now=NOW) == {"2026-12": "skipped"}
    assert len(responses.calls) == 1

    table = pq.read_table(settings.lake_dir / geonames.snapshot_key("2026-12"))
    assert table.column_names == [*geonames.COLUMNS, *geonames.LINEAGE]
    malaga = table.slice(0, 1).to_pylist()[0]
    assert malaga["name"] == "Málaga" and malaga["country_code"] == "ES"
    assert malaga["alternatenames"] == "Malaga,Malaka,Μάλαγα"
    assert malaga["population"] == "592346" and malaga["_snapshot"] == "2026-12"
    # An empty field is null, not "".
    assert table["alternatenames"].to_pylist()[5] is None


def test_quotes_in_names_are_text_not_quoting():
    fields = ["1", 'The "Village"', "The Village", "", "1.0", "2.0", "P", "PPL", "US", ""]
    fields += ["OK", "", "", "", "1500", "", "300", "America/Chicago", "2026-01-01"]
    table = geonames.parse_cities(("\t".join(fields) + "\n").encode())
    assert table["name"].to_pylist() == ['The "Village"']


def test_a_changed_format_is_refused():
    with pytest.raises(geonames.GeoNamesError):
        geonames.parse_cities(b"")
    with pytest.raises(geonames.GeoNamesError):
        geonames.parse_cities(_zipped(b"").replace(b"cities1000.txt", b"cities5000.txt"))
