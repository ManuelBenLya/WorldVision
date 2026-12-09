import pyarrow.parquet as pq
import pytest
import responses
from conftest import FIXTURES

from ingestion import ucdp

BASE = "https://ucdp.test/downloads"
FIXTURE = FIXTURES / "GEDEvent_v26_0_10.csv"
PAGE = """
<a href="ged/ged251-csv.zip"></a> <a href="ged/ged261-csv.zip"></a>
<a href="candidateged/GEDEvent_v25_01_25_12.csv"></a>
<a href="candidateged/GEDEvent_v26_01_26_06.csv"></a>
<a href="candidateged/GEDEvent_v26_01_26_09.csv"></a>
<a href="candidateged/GEDEvent_v26_0_10.csv"></a>
<a href="vpp/GEDEvent_v26_1_4_1101_2512.csv"></a>
"""


def test_select_releases_keeps_newest_final_and_later_candidates():
    assert [r.version for r in ucdp.select_releases(PAGE)] == ["26.1", "26.01.26.09", "26.0.10"]


def test_select_releases_fails_without_a_final_release():
    with pytest.raises(ucdp.UcdpError):
        ucdp.select_releases("<html></html>")


@responses.activate
def test_fetch_writes_text_columns_and_skips_existing(settings):
    settings = settings.model_copy(update={"ucdp_base_url": BASE})
    page = '<a href="ged/ged261-csv.zip"></a><a href="candidateged/GEDEvent_v26_0_10.csv"></a>'
    responses.get(f"{BASE}/", body=page)
    responses.get(f"{BASE}/candidateged/GEDEvent_v26_0_10.csv", body=FIXTURE.read_bytes())
    final = ucdp.parse_release("ged/ged261-csv.zip")
    path = settings.lake_dir / ucdp.release_key(final)
    path.parent.mkdir(parents=True)
    path.touch()

    result = ucdp.fetch_releases(settings)

    assert result == {"26.1": "skipped", "26.0.10": 2}
    monthly = settings.lake_dir / ucdp.release_key(
        ucdp.parse_release(f"candidateged/{FIXTURE.name}")
    )
    table = pq.read_table(monthly)
    assert "source_article" not in table.column_names
    assert table["best"].to_pylist() == ["3", "1"]
    assert table["conflict_name"].to_pylist() == [None, None]
    assert set(table["_release_kind"].to_pylist()) == {"monthly"}


def test_parse_csv_rejects_a_changed_format():
    with pytest.raises(ucdp.UcdpError):
        ucdp.parse_csv(b"id,unexpected\n1,2\n", "x.csv")
