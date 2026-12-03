"""Central configuration (WORLDVISION_ environment variables or a .env file)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WORLDVISION_", env_file=".env", extra="ignore")

    data_dir: Path = Path("data")
    gdelt_base_url: str = "https://data.gdeltproject.org/gdeltv2"
    worldbank_base_url: str = "https://api.worldbank.org/v2"
    ucdp_base_url: str = "https://ucdp.uu.se/downloads"
    http_timeout: float = 60.0
    max_workers: int = 8

    @property
    def lake_dir(self) -> Path:
        return self.data_dir / "lake"

    @property
    def warehouse_path(self) -> Path:
        return self.data_dir / "warehouse" / "worldvision.duckdb"


@lru_cache
def get_settings() -> Settings:
    return Settings()
