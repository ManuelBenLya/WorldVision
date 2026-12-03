# ADR-0003 · Airflow 3 as orchestrator

- **Status:** accepted
- **Date:** 2026-12-01

## Context

Options considered: Airflow, Dagster, Prefect and Kestra. One goal of the project is
employability, and Airflow is by far the orchestrator that shows up most in Data
Engineering job offers.

## Decision

- **Airflow 3.4** with `LocalExecutor` on Docker Compose: Postgres for metadata, plus
  api-server, scheduler and dag-processor services. No Celery or Redis, which add nothing
  on a single node.
- **dbt in an isolated venv** inside the image, to avoid dependency conflicts with
  Airflow.
- The `gdelt_events` DAG uses an **overlapping ingestion window** (1 h before and 30 min
  after the interval). Ingestion skips existing files, so the overlap is cheap and makes
  the DAG self-healing.

## Consequences

- ✅ A pattern interviewers recognise (TaskFlow API, BashOperator for dbt, retries with
  backoff).
- ⚠️ Dagster would have integrated dbt assets better. If model-level lineage is ever
  needed in the orchestrator, `astronomer-cosmos` is an option.
- ⚠️ Managed Airflow is not free. Phase 3 runs on AWS with EventBridge Scheduler and Lambda,
  and Airflow stays the orchestrator of the local stack
  ([ADR-0006](0006-aws-serverless-lakehouse.md)).
