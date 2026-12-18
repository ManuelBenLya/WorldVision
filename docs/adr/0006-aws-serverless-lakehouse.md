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

### Amendment (2026-12-09): what the dbt port settled

- **Every model and seed is an Iceberg table**, not only the incremental ones. The workgroup
  enforces its results location, so Hive tables created by dbt would land in the results
  bucket, which expires objects after 7 days. Iceberg tables live under
  `s3://<lake>/warehouse/`.
- **Reading little is designed in, not left to the engine.** Bronze is pruned on its
  `slot_date` partitions with `current_date` in the SQL: incremental runs read the last
  `bronze_lookback_days` (2 by default), and a backfill of older days is a run with a wider
  value. Dates are never computed in Jinja, because dbt caches parsed configs between runs.
  `fct_events` is partitioned by `date_added_day` (Iceberg names the partition of
  `day(date_added)` the same way, so the transform clashes with the column), and its merges
  only touch target rows of recent days (`incremental_predicates`). The lower bound of the
  map window is looked up first and inlined as a literal: compared with a subquery, Iceberg
  could not skip old files.
- **Silent differences found while porting**, besides those listed above: Trino's
  `[[:alnum:]]` matches accented letters, and `round()` of a double halfway between two
  decimals can go the other way. Story keys use `[a-z0-9]`, and the marts no longer round:
  the app formats numbers anyway.
- **Parity.** `make parity` builds the fixtures on both engines into `parity_*` databases
  and compares every model and seed: 27 of 27 identical. On the real lake (one year, 37.2
  million events, the same snapshot in S3 and locally) every mart matched, and so did a
  checksum of `fct_events`. A DuckDB build with the ported SQL also matched the build from
  before the port.
- **Measured cost**, eu-west-1, real lake:

  | Run | Billed scan | Cost |
  |---|---|---|
  | Full refresh of every model | about 3.2 GB | $0.016 |
  | Hourly map path (5 models, no tests) | about 0.27 GB | $0.0014 |
  | Daily `dbt build` with tests | about 1.5 GB | $0.007 |

  Hourly runs plus one daily build come to about $1.2 a month of Athena, under the
  estimate above. The 10 MB minimum per query makes up half of the daily build's bill.
- **For the serverless pipeline (milestone 5):** `UNLOAD` only writes timestamps with
  millisecond precision, so the export casts `timestamp(6)` columns to `timestamp(3)`, as
  the parity check already does. CSV query results lose the difference between NULL and an
  empty string, so data is read back through `UNLOAD` to Parquet. Hourly merges add small
  files and delete files to `fct_events`, so the schedule needs `OPTIMIZE` and `VACUUM`.

### Amendment (2026-12-09): the serverless pipeline as built

- **No reserved concurrency** (until 2026-12-18, below). The account's Lambda quota is
  10 concurrent executions, and AWS refuses any reservation that leaves fewer than 10
  unreserved. Instead,
  `transform` takes a lock object in S3 created with `If-None-Match`: a second run finds
  it and exits. A lock older than 16 minutes (longer than any run can last) was left by
  a killed run and is replaced with `If-Match`, so only one taker wins. The schedules
  never start two transformations together anyway: the hourly one skips 03:25, when the
  daily build runs.
- **The export prunes old serving runs**, keeping the last three, rather than an S3
  lifecycle rule: the snapshot the manifest names survives even if the pipeline stops
  for days.
- **Schedules (UTC):** ingestion at :02, :17, :32 and :47; the map path at :25 (`dbt run
  --selector hourly`); the full `dbt build` with tests at 03:25, followed by `OPTIMIZE`
  and `VACUUM` of the two merged tables; World Bank and UCDP on the 1st at 05:00. Each
  event carries its scheduled time.
- **The image** is Python 3.12 with no DuckDB (dbt-athena pins `mmh3 < 4.2`, which has no
  prebuilt wheels for newer Pythons), about 370 MB compressed. Functions point at it by
  digest; they exist only once an image has been pushed, and the schedules stay
  disabled until `pipeline_schedules_enabled` is set.
- **Backfills run inside Lambda**: an `ingest` event with `start` and `end` loads that
  range, about a day of GKG per call, at AWS bandwidth instead of the laptop's. A daily
  transform with a wider `bronze_lookback_days` then picks the days up. This filled the
  4–9 December gap, and hours of 3–4 December that had never been ingested.
- **Found while deploying:** Lambda has no `/dev/shm`, where dbt's multiprocessing locks
  live, so the handler swaps in threading locks before importing dbt. Terraform's
  `jsonencode` escapes `<` and `>`, which hid the `<aws.scheduler.scheduled-time>`
  placeholder from the scheduler until it was inserted after encoding.
- **Measured in Lambda:** a scheduled ingestion takes 1 to 3 seconds and up to 550 MB
  (1536 MB are configured because a one-day GKG backfill peaks near 1.1 GB); the hourly
  transformation about 70 seconds and the daily one about 165 seconds, both near 500 MB
  of the 1024 MB configured. That adds up to about 85,000 GB-seconds a month, within the
  400,000 Lambda gives for free.
- **Athena, corrected.** The hourly figure in the previous amendment was measured while
  the 4–9 December gap still emptied most of the map window. With a full window a
  scheduled hourly run bills about 0.54 GB including the export ($0.0027): about $2.2 a
  month of Athena with the daily build, still under the estimate. Most of it is the GKG headlines
  of the 7-day window, read again every hour; an incremental articles table would remove
  that if the cost ever matters.

### Amendment (2026-12-11): the public demo is a static site

- **Section 6 changes: no read-only key.** The demo is not Streamlit Community Cloud with
  a read-only key. A CloudFront distribution reads the lake's `serving/*` prefix with
  origin access control, and the web app's static build from a second private bucket
  ([ADR-0007](0007-static-web-front-end.md)). No IAM user or access key exists for the
  demo, and the lake still blocks all public access.
- **Section 4 is extended.** The export writes serving contract v2: one folder per table
  in each run, partitioned where the browser needs it, and a manifest that lists every
  file. `UNLOAD` writes no file for an empty result, so an empty table is listed with no
  files, and the parity check treats it as equal to an empty DuckDB table.

### Amendment (2026-12-12): Phase 3 closed, with measured costs

Figures are from Cost Explorer for the first days with the schedules on. They are
estimated by AWS and paid from credits.

| Day | S3 | Athena | Total |
|---|---|---|---|
| 2026-12-09 (lake upload, backfills, deploy) | $0.56 | $0.19 | $0.75 |
| **2026-12-10 (scheduled runs only)** | **$0.12** | **$0.06** | **$0.18** |
| 2026-12-11 (web deploy, parity runs) | $0.24 | $0.10 | $0.34 |

- **About $6 a month**, at the top of the $3–6 estimated in section 5.
- **S3 requests cost more than Athena**, against what section 5 assumed. On a scheduled
  day:
  - Athena reads Parquet and Iceberg files with about 230,000 ranged GETs ($0.09);
  - ingestion, dbt and the export add about 5,000 PUTs and LISTs ($0.03).

  Fewer, larger files would cut both. Options: an incremental articles table instead of
  re-reading the GKG window every hour, and the daily `OPTIMIZE` that already runs.
- **Within the Always Free quotas:**
  - Lambda: 2,300 to 3,000 GB-seconds a day, against 400,000 a month;
  - CloudFront: on pay-as-you-go, whose free tier is 1 TB and 10 million requests a
    month (December so far: 353 requests, 0.1 GB);
  - the Glue catalog, EventBridge Scheduler, SNS and the CloudWatch alarms.
- **Storage:** the lake holds 6.7 GB in about 43,000 objects. Its storage costs less than
  a cent a day.
- **Credits:** $138.00 left on 2026-12-12. The plan expires on **2027-04-07 09:29 UTC**,
  not 2027-04-08. At this rate the credits outlast the plan.
- **Bedrock** is billed apart: the one-off classifier comparison of ADR-0009 cost $0.77.
- **Phase 4 (streaming) is dropped** ([ADR-0010](0010-no-streaming-phase.md)). Its
  cheapest workable form would cost more than ten times this pipeline.
- **By mid-March 2027:** upgrade to a paid plan (about $6 a month) or `terraform destroy`.
  The lake can be rebuilt from GDELT's archive, World Bank and UCDP. The Terraform state
  bucket (bootstrap) goes last.

### Amendment (2026-12-18): reserved concurrency

The account's Lambda quota is now 1,000. `transform` reserves 1, as planned in section 3:
a scheduled run that meets a running one is throttled, and Lambda retries it within the
hour (`maximum_event_age_in_seconds`). The S3 lock stays, as a second guard. The news
chat's `ask` (ADR-0014) reserves 4, so a burst of requests can neither run up more
functions nor take the pipeline's concurrency.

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
