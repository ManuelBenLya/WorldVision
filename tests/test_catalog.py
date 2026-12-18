"""The Glue bronze tables declared in Terraform match what ingestion writes."""

from pathlib import Path

import pyarrow.parquet as pq
from conftest import FIXTURES, SAMPLE_CSV

from enrichment import headlines, story_groups
from ingestion import catalog, geonames, ucdp, worldbank
from ingestion.gdelt import core
from ingestion.gdelt.events import EVENTS
from ingestion.gdelt.gkg import GKG

TERRAFORM_FILE = Path(__file__).parents[1] / "infra/terraform/platform/bronze_tables.json"


def test_terraform_file_is_up_to_date():
    assert TERRAFORM_FILE.read_text() == catalog.render(), "Stale file: run `make bronze-schema`"


def _written_columns(settings, table: str) -> list[dict[str, str]]:
    [path] = (settings.lake_dir / "bronze" / table).rglob("*.parquet")
    return [
        {"name": field.name.lower(), "type": catalog.GLUE_TYPES[field.type]}
        for field in pq.read_schema(path)
    ]


def test_glue_columns_match_the_parquet_files_ingestion_writes(settings):
    core.ingest_file(EVENTS, SAMPLE_CSV, settings)
    core.ingest_file(GKG, FIXTURES / "20261201210000.gkg.csv", settings)
    worldbank.load_file(FIXTURES / "worldbank_indicators.json", settings)
    ucdp.load_file(FIXTURES / "GEDEvent_v26_0_10.csv", settings)
    headlines.load_file(FIXTURES / "headline_labels.csv", settings.lake)
    story_groups.load_file(FIXTURES / "story_groups.csv", settings.lake)
    geonames.load_file(FIXTURES / "cities1000.txt", settings)

    tables = catalog.bronze_tables()
    assert len(tables) == 7
    for name, table in tables.items():
        assert _written_columns(settings, name) == table["columns"], name
