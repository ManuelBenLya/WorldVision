"""
### slow_sources

Monthly refresh of the sources that change rarely (World Bank, UCDP and GeoNames'
cities, as the `slow_sources` Lambda in AWS). It only writes bronze, never DuckDB, so it
cannot collide with `gdelt_events`, whose next `dbt build` picks the new files up.
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import dag, task


@dag(
    dag_id="slow_sources",
    schedule="@monthly",
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 3, "retry_delay": timedelta(minutes=10)},
    tags=["worldbank", "ucdp", "geonames", "bronze"],
    doc_md=__doc__,
)
def slow_sources():
    @task
    def fetch_worldbank() -> dict[str, int]:
        from ingestion.settings import Settings
        from ingestion.worldbank import fetch_indicators

        return fetch_indicators(Settings())

    @task
    def fetch_ucdp() -> dict[str, int | str]:
        from ingestion.settings import Settings
        from ingestion.ucdp import fetch_releases

        return fetch_releases(Settings())

    @task
    def fetch_geonames() -> dict[str, int | str]:
        from ingestion.geonames import fetch_cities
        from ingestion.settings import Settings

        return fetch_cities(Settings())

    fetch_worldbank()
    fetch_ucdp()
    fetch_geonames()


slow_sources()
