# ADR-0001 · Local-first with DuckDB + dbt

- **Status:** accepted
- **Date:** 2026-12-01
- **Amended by:** [ADR-0006](0006-aws-serverless-lakehouse.md): the cloud target is AWS Athena, not BigQuery

## Context

The project must be developable at zero cost on a laptop and migrate to the cloud later
(phase 3, BigQuery). Initial volume is moderate: GDELT Events produces about 100,000
events a day (≈ 9 MB/day of zstd-compressed Parquet).

## Decision

- **DuckDB** as the local warehouse: embedded, serverless columnar engine that reads
  Parquet directly (`read_parquet` with Hive partitioning).
- **dbt-core** for transformations, with the `dbt-duckdb` adapter now and `dbt-bigquery`
  in phase 3.
- Engine-dependent functions (date parsing, domain extraction) are wrapped in
  `adapter.dispatch` macros (`macros/gdelt_parsing.sql`), so switching engines does not
  require touching the models.

## Consequences

- ✅ Development cycle of seconds: a full `dbt build` over 2 days takes ≈ 3 s.
- ✅ The same dbt logic is reused on BigQuery.
- ⚠️ DuckDB allows **a single writer**: the DAG uses `max_active_runs=1`, and `dbt`
  should not be run by hand while Airflow is writing.
- ⚠️ The DuckDB file format must be compatible between the local environment and the
  Airflow image: versions are pinned in `orchestration/Dockerfile`.
