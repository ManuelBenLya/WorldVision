# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

WorldVision: a portfolio Data Engineering project, an observatory of world events built on GDELT 2.0, World Bank and UCDP. The flagship product (Phase 2) is a per-country instability index, labelled experimental because the backtest did not support using it to detect violence. The project grows in phases (see the README roadmap): local batch → AWS (S3, Athena, Lambda; ADR-0006) → streaming → NLP/RAG. Don't start a phase until the previous one is deployed and documented.

Everything in the repo is written in **English**: code identifiers (following standard Python/SQL/dbt naming), comments, docs, ADRs and user-facing strings.

## Commands

The environment is a plain venv at `.venv` (pip, not uv). The Makefile exports `WORLDVISION_DATA_DIR=$(CURDIR)/data`. **dbt fails without `WORLDVISION_DATA_DIR` set to an absolute path**, so when running dbt directly, `export WORLDVISION_DATA_DIR=$PWD/data` first.

```bash
make setup                      # venv + pip install -e ".[dev]" + dbt deps
make lint / make fmt            # ruff check + ruff format
make test                       # pytest (tests/ only, no network: HTTP mocked with `responses`)
.venv/bin/pytest tests/test_gdelt_ingest.py::test_ingest_slot_verifies_md5   # single test
make backfill DAYS=2            # GDELT events into data/lake (worldvision gdelt backfill --feed events)
make backfill-gkg GKG_DAYS=7    # GKG (headlines/images); ~670 MB/day download, only needed for the map window
make latest                     # latest 15-min slot of both feeds (MD5-verified)
make dbt-build                  # dbt build into data/warehouse/worldvision.duckdb, then `worldvision serving export`
make web-setup                  # npm ci in web/ (Node 26, web/.nvmrc)
make web-dev                    # web app on :5173; Vite serves $WORLDVISION_DATA_DIR/serving at /serving
make web-lint / web-test        # ESLint + Prettier + tsc / Vitest (cd web && npx vitest run src/map for one folder)
make web-e2e                    # Playwright smoke tests: production build on the serving layer of WORLDVISION_DATA_DIR
make web-deploy                 # build + upload to the web bucket behind CloudFront (AWS_PROFILE=worldvision)
make ci                         # what GitHub Actions runs: lint, test, fixture lake, dbt build
make up / make down             # Postgres (pgvector, host port 5433) + Airflow 3.4 (UI on 127.0.0.1:8080, no login)
make sources                    # World Bank indicators + UCDP releases into bronze (dbt build needs both)
make validate                   # backtest the index against UCDP (reads the warehouse)
make seeds-refresh              # regenerate ref_countries.csv / ref_cameo_event_codes.csv from GeoNames + GDELT
make tf-check                   # terraform fmt + validate of infra/terraform (no AWS credentials)
make tf-plan / make tf-apply    # AWS changes, always with AWS_PROFILE=worldvision (see infra/terraform/README.md)
make lake-sync                  # upload local bronze files missing from the S3 lake
make bronze-schema              # regenerate infra/terraform/platform/bronze_tables.json after changing ingested columns
make dbt-build-aws              # dbt build on Athena from the S3 lake (ARGS='-s fct_events+' to narrow it)
make parity                     # build the fixtures on DuckDB and on Athena and compare every model row by row
make aws-image                  # build + push the Lambda image, record its tag in platform/pipeline.auto.tfvars (then tf-plan/tf-apply)
make aws-run FN=transform EVENT='{"mode": "hourly"}'   # invoke a pipeline function now and wait for it
```

dbt on a single model: `.venv/bin/dbt build --project-dir transform --profiles-dir transform -s fct_events+`.
To reproduce CI without touching real data, point `WORLDVISION_DATA_DIR` at a temp dir, then `make fixture-lake` (events, GKG, World Bank and UCDP fixtures), `dbt build`, `worldvision serving export`. `tests/test_pipeline_e2e.py` does exactly this end to end (it needs dbt in the venv; it's slow, ~40 s: the second `dbt build` takes the incremental path) and checks the exported files against the manifest. CI then runs `make web-e2e` on that export (`.ci-data/` with `make ci`).

## Architecture

Data flow: `ingestion/` (Python) → `data/lake/bronze/<feed>/date=YYYY-MM-DD/<YYYYMMDDHHMMSS>.parquet` → dbt on DuckDB reads the Parquet directly via `external_location` in `transform/models/staging/gdelt/_gdelt__sources.yml` → staging (views) → intermediate (views) → marts (tables) → `serving/export.py` writes a run of Parquet files + `_manifest.json` to `data/serving/` → `web/` (React app that reads those files in the browser). Airflow (`orchestration/dags/gdelt_events.py`) runs every 15 min: ingest events ∥ ingest GKG → `dbt build` → export.

Ingestion writes through `ingestion/lake.py`, by lake-relative key, to `data/lake` or to S3 when `WORLDVISION_LAKE_URI=s3://<bucket>` (Phase 3, ADR-0006). In AWS, Athena reads the same files through Glue tables in the `bronze` database, declared in `infra/terraform/platform/bronze.tf`. The same dbt project runs there as target `aws` (dbt-athena): sources resolve to those Glue tables, and models become Iceberg tables under `s3://<lake>/warehouse/` in the `staging`, `intermediate`, `marts` and `reference` Glue databases.

The AWS pipeline is one container image (`orchestration/aws/Dockerfile`) behind three Lambda functions (`orchestration/aws/handlers.py`), started by EventBridge Scheduler (`infra/terraform/platform/{pipeline,schedules}.tf`): `ingest` (one GDELT feed every 15 min, same window as the DAG; an event with `start`/`end` backfills that range inside Lambda), `transform` (hourly: `dbt run --selector hourly`, the map path; daily at 03:25 UTC: full `dbt build` + Iceberg `OPTIMIZE`/`VACUUM`; both then export) and `slow_sources` (monthly). `serving/athena.py` exports with `UNLOAD` to `s3://<lake>/serving/runs/<run_id>/<table>/`, then rewrites `serving/_manifest.json` to point at the run and keeps the last 3 runs. CloudFront (`infra/terraform/platform/web.tf`, ADR-0007) serves the web build from its own bucket and `/serving/*` from the lake, both private and read with origin access control.

- **Feeds**: `ingestion/gdelt/core.py` is the generic engine (slots, download, MD5, atomic idempotent writes). Each GDELT file type is a `Feed(name, suffix, parse)`: `events.py` (`EVENTS`, 61 cols) and `gkg.py` (`GKG`, projected to 11 of 27 cols at ingest: GCAM is 70% of the volume). A new GDELT file type (e.g. the `*.translation.*` non-English feeds) is just a new `Feed`.
- **Slow sources**: `ingestion/worldbank.py` and `ingestion/ucdp.py` write bronze only; the monthly DAG `slow_sources` runs them and the next 15-min `dbt build` picks them up. UCDP uses the public download files (no token) and precedence final > quarterly > monthly.
- **Instability index**: `int_country_daily_signals` (incremental by day, counts deduplicated incidents) → `mart_country_instability`. Parameters are dbt vars; formulas, validation definitions and results are in `docs/index-methodology.md`. `validation/backtest.py` repeats the default weights, so change both together. Don't tune parameters against the backtest period.
- **The web app never touches DuckDB or Athena**: it reads the files `_manifest.json` lists, and polls the manifest every 60 s. Adding a table means adding it to `SERVING_TABLES` in `serving/contract.py` (both exports read it), shaped for the browser by a view in `transform/models/serving/` (`srv_*`, schema `marts`, in the `hourly` selector).
- **Map unit = a news story, not a CAMEO event.** `int_map__articles` (one row per article in the `map_window_days` window, anchored on the latest `date_added`, not on wall-clock time) → `mart_map_stories` groups syndicated articles by normalized headline (`story_key`). `mart_map_story_events` holds the events behind each story for the detail panel. The web reads them through `srv_map_points` (partitioned by the UTC day of `last_seen`, so the map loads only its window's days), `srv_story_details` and `srv_story_events` (64 shards, so a click loads one). Events and GKG join on `SOURCEURL = DocumentIdentifier`.

Invariants that span several files (break them and things fail in non-obvious ways):

- **Bronze is all strings.** `ingestion/gdelt/events.py::parse_export` reads all 61 GDELT columns (names in `ingestion/gdelt/schema.py`) as `pa.string()` and adds the lineage columns `_source_file`, `_slot_ts` and `_ingested_at`. Typing happens only in `stg_gdelt__events.sql` with `try_cast`. The singular test `assert_gdelt_casts_succeed` measures cast failures. Don't add typing to the ingestion.
- **Idempotency by path.** One Parquet per slot, at a deterministic key, written atomically by `Lake.write_parquet` (local: tmp + rename; S3: one PUT, visible only when complete). Re-ingesting overwrites; ingestion skips existing files unless `--overwrite`. `ingest_slots` lists each date folder once instead of checking every slot (S3 bills each request).
- **Glue bronze columns are generated.** `ingestion/catalog.py` renders `bronze_tables.json`, which Terraform reads. After changing the columns ingestion writes, run `make bronze-schema` and `make tf-plan`/`tf-apply`; `tests/test_catalog.py` fails until then. The GDELT tables are partitioned by `slot_date` with partition projection over the `date=` folders (not named `date`: it clashes with GKG's `DATE` column).
- **`fct_events` is incremental on `ingested_at`**, not on the event date, so out-of-order backfills get picked up. It uses delete+insert on `event_id` with a lookback var. Changing anything it joins (e.g. the FIPS mapping or the seeds) requires `dbt build --full-refresh -s fct_events+`.
- **The GKG source is read without `hive_partitioning`**: the `date=` partition column clashes with GKG's own `DATE` column (DuckDB identifiers are case-insensitive), and the bare `DATE` keyword needs quoting (`'"DATE"'`).
- **GDELT geo country codes are FIPS 10-4, not ISO.** `int_fips_to_iso3` maps them (GeoNames + `seeds/ref_fips_overrides.csv` with priority). Non-country codes (oceans) go in `seeds/ref_fips_non_country.csv`. `assert_action_fips_mapped` warns when a new unmapped FIPS shows up: fix it by adding a seed row, not with SQL.
- **Generated vs. manual seeds.** `ref_countries.csv` and `ref_cameo_event_codes.csv` are overwritten by `make seeds-refresh`. Manual fixes live in separate seeds (`ref_cameo_event_codes_extra.csv`, `ref_fips_*`) that get unioned in staging. Never hand-edit the generated ones.
- **The "NA" literal** (Namibia ISO-2, North America continent) is loaded as NULL by the dbt seed loader. It is reconstructed in `stg_reference__countries` and guarded by `assert_namibia_iso2_preserved`.
- **One dbt project, two engines.** Write SQL that DuckDB and Trino both accept; where the syntax differs, use a dispatch macro (`macros/portable_sql.sql`, `gdelt_parsing.sql`, `lake_windows.sql`; `default__` = DuckDB, `athena__` = Athena). Not on Athena: `QUALIFY` (rank in a subquery), `::`, `//`, `left()`, `md5()` (use `dbt.hash`), qualified references to a `USING` join column, and unquoted bronze columns starting with `_`. Silent differences: Trino truncates integer division (cast first), its `greatest`/`least` return NULL if any argument is NULL (coalesce the arguments), its `[[:alnum:]]` matches accented letters (use `[a-z0-9]`), and `round()` of a double halfway between two decimals may go the other way (marts don't round; the app formats). Write intervals as `interval '7' day`. After changing SQL, run `make parity`: it builds the fixtures on both engines and compares every model. `generate_schema_name` produces plain schemas (`staging`, `intermediate`, `marts`, `reference`), prefixed by `WORLDVISION_SCHEMA_PREFIX` when set (`make parity` uses `parity_`).
- **Athena reads as little as it can.** Its tables are Iceberg (`+table_type`): the workgroup enforces its results location, so Hive tables would land in the results bucket, which expires objects after 7 days. Incremental runs add `recent_partitions_filter` (the last `bronze_lookback_days` of bronze `slot_date` partitions) and merge only into recent target rows (`fct_events` is partitioned by `date_added_day`; `day(date_added)` would clash with that column's name), and the map window bound is looked up first and inlined so Iceberg skips old files. Tests on bronze-backed staging views filter `slot_date` on Athena too. A backfill of older days on Athena needs a run with `--vars '{bronze_lookback_days: N}'`. Never compute dates in Jinja when the model is parsed: dbt caches parsed configs between runs. Use `current_date` in the SQL instead.
- **The 15-min slot names run ahead of the clock**, and missing slots return 404 (status `missing`, not an error). Schedulers call `core.ingest_window` (the DAG now, a Lambda in Phase 3), which ingests an overlapping window (−1 h / +30 min) and relies on skip-existing to self-heal.
- **Serving contract v2** (`serving/contract.py`, ADR-0007): both exports write `runs/<run_id>/<table>/[col=value/]*.parquet`, then switch the manifest, which lists every file with rows and partition (a browser cannot list S3). Runs are never modified, only pruned. For `UNLOAD … partitioned_by` the partition column must be last in the SELECT (`unload_select_list(last=…)`); both `UNLOAD` and DuckDB's `PARTITION_BY` leave it out of the files. `UNLOAD` writes no file for an empty result, so the table is listed with no files.
- **The story shard formula exists twice**: the `story_shard` macro (`transform/macros/serving.sql`) and `web/src/data/shard.ts`. Change both; `tests/test_pipeline_e2e.py` and `shard.test.ts` check them against the export.
- **Parquet timestamps differ by engine**: DuckDB writes INT64, Athena `UNLOAD` INT96. The web reader (`web/src/data/parquet.ts`) turns both into epoch ms (UTC); `parquet.test.ts` covers both encodings.
- **Memory**: DuckDB is capped (`WORLDVISION_DUCKDB_MEMORY_LIMIT`), dbt runs one thread and source quality tests only scan `quality_lookback_days`. Load bulk history with Airflow stopped.
- **Staging views embed the absolute data path** of whoever built them (container or host): after switching, rebuild the views you select downstream of.
- **DuckDB allows a single writer.** The DAG has `max_active_runs=1`. Don't run dbt locally while Airflow is writing. DuckDB/dbt versions are pinned in `orchestration/Dockerfile` (dbt lives in an isolated venv at `/home/airflow/dbt-venv`) so the file format matches the local `.venv`. Bump them together.
- **Code is mounted into the Airflow containers** (`ingestion/`, `serving/`, `transform/`, `data/` → `/opt/worldvision/...`, with `PYTHONPATH=/opt/worldvision`). Python/DAG changes don't need an image rebuild; dependency changes do (`orchestration/requirements-airflow.txt`).
- **The Lambda image bakes the code in**: any change to `ingestion/`, `serving/`, `transform/` or the handlers reaches AWS only after `make aws-image` + `make tf-plan`/`tf-apply` (functions are pinned by digest). It is Python 3.12 (dbt-athena pins `mmh3<4.2`, which has no wheels for newer Pythons) with dependencies pinned in `orchestration/aws/requirements.txt` to the local `.venv` versions, and no DuckDB: don't import `duckdb` at module level in code the handlers load. Both images build from the repo root, trimmed by `/.dockerignore` (keeps `data/`, `.venv` and `infra/` with its private tfvars out of the context).
- **The cloud transformation runs one at a time through an S3 lock** (`pipeline/transform.lock`, created with `If-None-Match`): the account's Lambda concurrency quota (10) is too low to reserve concurrency. `make dbt-build-aws` from the laptop does not take the lock, so disable the schedules or use `make aws-run` while they are on. The functions exist only once `pipeline_image_tag` is set, and the schedules run only with `pipeline_schedules_enabled = true` in `terraform.tfvars`.

## Web (`web/`)

React 19 + strict TypeScript + Vite, Node 26. Routes in `web/src/App.tsx` (`/`, `/dashboard`, `/instability`), each page a lazy chunk in `web/src/pages/`; filters and the selected story (`?story=<id>`) live in the URL. Data layer in `web/src/data/`: TanStack Query fetches the manifest every 60 s, and files by path with `staleTime: Infinity` (a run's files never change). Parquet is read with hyparquet + `fzstd` (ZSTD only: both exports write ZSTD); INT64 values arrive as `BigInt` and are converted to `Number`. Map: MapLibre GL on CARTO's keyless basemaps (`VITE_BASEMAP=none` draws a plain background for offline tests); stories sharing a coordinate get a deterministic spiral offset so each one stays clickable, and `setData` keeps the camera. Charts and choropleths: Observable Plot (`web/src/charts/`). Colours come from `web/src/theme.ts`: a palette validated with the dataviz skill's `validate_palette.js --pairs all`. A map compares every colour against every other, which caps it at **3 categorical colours** (conflict / protest / cooperation) plus gray, so don't add a 4th hue. Dark mode flips the sequential ramp (`sequentialRamp`). DuckDB `sum()` over integers returns HUGEINT: cast serving sums to `bigint` (guarded by the test `assert_serving_marts_no_hugeint`). The CSP in `web.tf` must list any new external host the app fetches from. Phase 4 plan: push streaming updates to the web map.

## Conventions

- Record real data problems found during profiling in `docs/data-quality.md` (problem / how detected / impact / fix), and architectural decisions as ADRs in `docs/adr/`.
- dbt tests use the dbt ≥1.10 syntax (`data_tests:` with `arguments:`). The only package is `dbt_utils`.
- DuckDB 2.x: relations no longer have `fetchone()`. Use `.fetchall()`.
