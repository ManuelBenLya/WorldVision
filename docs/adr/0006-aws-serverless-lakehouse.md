# ADR-0006 · Phase 3 on AWS: a serverless lakehouse within the free plan

- **Status:** accepted
- **Date:** 2026-12-03
- **Amends:** ADR-0001 (the cloud target is Athena, not BigQuery), ADR-0003 (Airflow stays
  local)

## Context

Phases 1 and 2 run only on a laptop: the pipeline stops when it is off, and nobody else can
see the result. The roadmap planned Phase 3 on GCP (GCS, BigQuery, Terraform). The project
owner chose AWS instead, with one hard constraint: **no out-of-pocket cost**.

The account is on the AWS **free plan** (accounts created since July 2025): up to $200 in
credits, no charges possible, and Always Free offers within monthly limits. It ends after
six months or when the credits run out, whichever comes first; the account then closes and
is deleted after 90 days unless it is upgraded to a paid plan. This account has until about
**2027-04-08**.

## Decisions

### 1. Serverless lakehouse: S3 + Glue Data Catalog + Athena

| Local | AWS |
|---|---|
| `data/lake` (Parquet, same layout) | S3 `lake/bronze/...` |
| DuckDB | Athena (Trino engine) over Glue Data Catalog tables; Iceberg for incremental tables |
| `data/serving` | S3 `serving/<run>/` and `_manifest.json` |
| Airflow every 15 min | EventBridge Scheduler → Lambda |

S3 and Athena map one-to-one onto the GCS and BigQuery plan: storage is billed by the GB
and compute by the data scanned, with nothing running between jobs.

Rejected:

| Option | Why not |
|---|---|
| MWAA (managed Airflow) | Hundreds of dollars a month, even at the smallest size |
| Redshift Serverless | Billed per RPU-hour with a minimum capacity; far over budget |
| The current Docker stack on EC2 | Needs 8 GB or more of RAM (the scheduler peaks at 5.7 GB): tens of dollars a month, plus a public IPv4 address |
| Glue crawlers and Glue jobs | Billed per DPU-hour. Bronze tables are declared in Terraform instead |
| Lambda inside a VPC | Needs a NAT gateway (about $32 a month). The functions only call public endpoints |

### 2. One dbt project, two engines

DuckDB stays the engine for local development and CI, which keeps running offline with no
credentials. Athena is the `aws` target, through `dbt-athena`. Engine-specific SQL follows
ADR-0001: portable SQL first, dispatch macros (`athena__`) where syntax differs. A parity
check builds the fixture lake on both engines and compares the marts, because some
differences change results without raising errors (integer division truncates in Trino;
`greatest` returns NULL if any argument is NULL).

Incremental models become Iceberg tables with `merge` on Athena. Scheduled runs only read
recent `date` partitions of bronze; loading old dates is an explicit run with `--vars`.

### 3. Orchestration: EventBridge Scheduler and Lambda

One container image holds the ingestion code, dbt and the project. Its handlers run:

- ingestion of each GDELT feed every 15 minutes, with the same overlapping window as the
  DAG;
- the transformation every hour: only the map path, plus the full `dbt build` with tests
  once a day, then the serving export;
- World Bank and UCDP monthly.

The transformation has a reserved concurrency of 1, the equivalent of
`max_active_runs=1`. Airflow remains the orchestrator of the local stack (ADR-0003).

### 4. Serving keeps the atomic switch of ADR-0004

Each export unloads the marts to a new `serving/<run_id>/` prefix and then rewrites
`serving/_manifest.json` to point at it. A single object PUT is atomic, so readers see the
old run or the new one, never a mix. Old prefixes expire after two days.

### 5. Cost guardrails

- Athena is almost the whole cost: $5 per TB scanned with a 10 MB minimum per query, so the
  number of queries matters as much as their size. Hence the hourly run of the map path
  only, and incremental Iceberg tables that read compacted data instead of thousands of
  15-minute files.
- The Athena workgroup enforces its configuration and a per-query scan limit.
- AWS Budgets alerts on actual and forecast spend; CloudWatch alarms on Lambda errors.
- Encryption with SSE-S3 rather than customer KMS keys ($1 a month each), and SSM Parameter
  Store rather than Secrets Manager.
- Estimate: $3-6 a month of credits with hourly runs, under $1 with daily runs. It is
  measured in Cost Explorer after a week and recorded in the README.

### 6. Security

- Least-privilege IAM roles per function. No credentials or account identifiers in the
  repository; the alert email lives in a git-ignored `terraform.tfvars`.
- Terraform state lives in a versioned, private S3 bucket with native locking.
- Every bucket blocks public access. The public demo (Streamlit Community Cloud) reads the
  serving prefix with a read-only key kept in the platform's secrets.
- The account must not join AWS Organizations or Control Tower: doing so moves it to the
  paid plan.

## Consequences

- ✅ The pipeline runs without the laptop, and the result has a public URL.
- ✅ Everything is code: `terraform destroy` removes it, and the lake can be rebuilt from
  GDELT's archive.
- ✅ The same models are tested offline (DuckDB) and run in the cloud (Athena).
- ⚠️ Two SQL dialects to keep in step, guarded by the parity check.
- ⚠️ Airflow is not part of the cloud deployment.
- ⚠️ The free plan expires around 2027-04-08. By mid-March 2027 the owner decides between
  upgrading (estimated cost above) and `terraform destroy`; the demo stops if the account
  closes.
- ⚠️ Free-plan limits and Always Free quotas are checked on the account itself before
  relying on them.
