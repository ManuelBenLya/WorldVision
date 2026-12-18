"""
### gdelt_events

Every 15 minutes:

1. **ingest_events** and **ingest_gkg** (in parallel): download GDELT Events and GKG slots
   into bronze over a wide window around the scheduled interval (1 h before, 30 min
   after). Ingestion skips existing files, so the overlap is cheap and **self-healing**:
   if a run fails, the next one recovers what was missing.
2. **dbt_build**: seeds + models + tests. `fct_events` is incremental on `_ingested_at`.
3. **export_serving**: atomic Parquet snapshots of the marts for the dashboard, which
   therefore never reads DuckDB while dbt is writing (ADR-0004).

`max_active_runs=1` because DuckDB allows only one writer at a time.

The LLM steps of the AWS hourly run (headline labels, ADR-0011; story groups, ADR-0012)
are not tasks here: locally they run by hand (`worldvision headlines classify`,
`worldvision stories group`, then `dbt run -s mart_map_stories+ mart_map_story_events+`).
The AWS pipeline already pays Bedrock for the same headlines, and the containers have no
AWS credentials. Until they run, new stories keep the word list's colour and GDELT's place.
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import dag, get_current_context, task

DBT_BIN = "/home/airflow/dbt-venv/bin/dbt"
DBT_DIR = "/opt/worldvision/transform"
DBT_FLAGS = f"--project-dir {DBT_DIR} --profiles-dir {DBT_DIR} --no-use-colors"


def _ingest_window(feed_name: str) -> dict[str, int]:
    from ingestion.gdelt import core
    from ingestion.gdelt.events import EVENTS
    from ingestion.gdelt.gkg import GKG
    from ingestion.settings import Settings

    feed = {"events": EVENTS, "gkg": GKG}[feed_name]
    ctx = get_current_context()
    # Manual runs in Airflow 3 may have no data interval.
    end = ctx.get("data_interval_end") or pendulum.now("UTC")
    start = ctx.get("data_interval_start") or end - timedelta(minutes=15)
    # Raises if any slot failed, so Airflow retries; slots already loaded are skipped.
    return core.ingest_window(feed, Settings(), start=start, end=end)


@dag(
    dag_id="gdelt_events",
    schedule="*/15 * * * *",
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={
        "retries": 3,
        "retry_delay": timedelta(minutes=2),
        "retry_exponential_backoff": True,
    },
    tags=["gdelt", "bronze", "dbt", "serving"],
    doc_md=__doc__,
)
def gdelt_events():
    @task
    def ingest_events() -> dict[str, int]:
        return _ingest_window("events")

    @task
    def ingest_gkg() -> dict[str, int]:
        return _ingest_window("gkg")

    dbt_build = BashOperator(
        task_id="dbt_build",
        bash_command=(
            f"cd {DBT_DIR} && "
            f"([ -d dbt_packages/dbt_utils ] || {DBT_BIN} deps {DBT_FLAGS}) && "
            f"{DBT_BIN} build {DBT_FLAGS}"
        ),
        env={"WORLDVISION_DATA_DIR": "/opt/worldvision/data"},
        append_env=True,
    )

    @task
    def export_serving() -> dict:
        from ingestion.settings import Settings
        from serving.contract import summary
        from serving.export import export_marts

        return summary(export_marts(Settings()))

    [ingest_events(), ingest_gkg()] >> dbt_build >> export_serving()


gdelt_events()
