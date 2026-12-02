import pyarrow.parquet as pq
import pytest
import responses

from ingestion import worldbank

BASE = "https://worldbank.test/v2"
INDICATOR = "SP.POP.TOTL"


@pytest.fixture
def wb_settings(settings):
    return settings.model_copy(update={"worldbank_base_url": BASE})


def _row(iso3, year, value):
    return {
        "indicator": {"id": INDICATOR},
        "country": {"value": iso3},
        "countryiso3code": iso3,
        "date": year,
        "value": value,
    }


def _mock_countries():
    countries = [{"id": "ESP", "region": {"id": "ECS"}}, {"id": "WLD", "region": {"id": "NA"}}]
    responses.get(f"{BASE}/country", json=[{"pages": 1}, countries])


@responses.activate
def test_fetch_paginates_and_keeps_countries_with_values(wb_settings):
    _mock_countries()
    url = f"{BASE}/country/all/indicator/{INDICATOR}"
    responses.get(url, json=[{"pages": 2}, [_row("ESP", "2025", 49355143), _row("WLD", "2025", 1)]])
    responses.get(url, json=[{"pages": 2}, [_row("ESP", "2024", None), _row("ESP", "2023", 1.5)]])

    assert worldbank.fetch_indicators(wb_settings, (INDICATOR,)) == {INDICATOR: 2}

    [path] = (wb_settings.lake_dir / "bronze" / worldbank.TABLE).glob("snapshot=*/*.parquet")
    table = pq.ParquetFile(path).read()
    assert table.column("year").to_pylist() == ["2025", "2023"]
    assert table.column("value").to_pylist() == ["49355143", "1.5"]  # bronze is text


@responses.activate
def test_fetch_rejects_error_payload_without_writing(wb_settings):
    _mock_countries()
    responses.get(
        f"{BASE}/country/all/indicator/{INDICATOR}",
        json=[{"message": [{"id": "120", "value": "not valid"}]}],
    )

    with pytest.raises(worldbank.WorldBankError):
        worldbank.fetch_indicators(wb_settings, (INDICATOR,))
    assert not (wb_settings.lake_dir / "bronze" / worldbank.TABLE).exists()
