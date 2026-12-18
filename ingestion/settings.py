"""Central configuration (WORLDVISION_ environment variables or a .env file)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from ingestion.lake import Lake, open_lake


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WORLDVISION_", env_file=".env", extra="ignore")

    data_dir: Path = Path("data")
    # Where ingestion writes bronze: <data_dir>/lake by default, s3://<bucket> in AWS.
    lake_uri: str | None = None
    gdelt_base_url: str = "https://data.gdeltproject.org/gdeltv2"
    worldbank_base_url: str = "https://api.worldbank.org/v2"
    ucdp_base_url: str = "https://ucdp.uu.se/downloads"
    geonames_base_url: str = "https://download.geonames.org/export/dump"
    http_timeout: float = 60.0
    max_workers: int = 8
    # Athena (Phase 3): the same variables the dbt profile reads.
    athena_workgroup: str = "worldvision"
    schema_prefix: str = ""
    # Map headlines labelled per transformation run, the model (a key of
    # enrichment.headlines.MODELS, chosen in ADR-0011) and its Bedrock spend cap. A
    # backlog drains over several runs, newest first.
    classify_max_stories: int = 5000
    classify_model: str = "gpt-oss-120b-flex"
    classify_max_usd: float = 0.30
    # Map stories grouped by event per run (ADR-0012), and the Bedrock spend cap. Titan's
    # quota (600 requests a minute) sets the pace: 2,000 stories take about 4 minutes, and
    # a backlog drains over several runs, newest first.
    group_max_stories: int = 2000
    group_max_usd: float = 0.01

    @property
    def lake_dir(self) -> Path:
        """The local lake, which dbt on DuckDB reads."""
        return self.data_dir / "lake"

    @property
    def lake(self) -> Lake:
        """The lake ingestion writes to: lake_uri if set, otherwise lake_dir."""
        return open_lake(self.lake_uri or str(self.lake_dir))

    @property
    def warehouse_path(self) -> Path:
        return self.data_dir / "warehouse" / "worldvision.duckdb"


@lru_cache
def get_settings() -> Settings:
    return Settings()
