SHELL := /bin/bash
VENV  ?= .venv
BIN   := $(VENV)/bin
DBT   := $(BIN)/dbt --no-use-colors
DBT_ARGS := --project-dir transform --profiles-dir transform
DAYS ?= 2
GKG_DAYS ?= 7

export WORLDVISION_DATA_DIR ?= $(CURDIR)/data

# Targets (e.g. ci: lint → test → … → dbt-build) are sequential: never parallelize,
# even if the environment sets MAKEFLAGS=-j.
.NOTPARALLEL:

.PHONY: help setup lint fmt test backfill backfill-gkg latest sources seeds-refresh dbt-deps dbt-build \
        serving validate dbt-docs fixture-lake ci up down logs clean \
        tf-bootstrap tf-init tf-plan tf-apply tf-check bronze-schema lake-sync dbt-parse-aws dbt-build-aws \
        parity aws-image aws-run web-setup web-dev web-lint web-test web-build web-e2e web-deploy \
        diagrams

help:  ## Show this help
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

setup:  ## Create the venv, install dependencies and dbt packages
	test -d $(VENV) || python3 -m venv $(VENV)
	$(BIN)/pip install -q --upgrade pip
	$(BIN)/pip install -q -e ".[dev,aws]"
	$(BIN)/pre-commit install || true
	$(MAKE) dbt-deps

lint:  ## Ruff (lint + format check)
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .

fmt:  ## Format the code
	$(BIN)/ruff check --fix .
	$(BIN)/ruff format .

test:  ## Unit tests
	$(BIN)/pytest

backfill:  ## Backfill GDELT events (DAYS=n)
	$(BIN)/worldvision gdelt backfill --feed events --days $(DAYS)

backfill-gkg:  ## Backfill GKG headlines and images (GKG_DAYS=n, ~670 MB/day download)
	$(BIN)/worldvision gdelt backfill --feed gkg --days $(GKG_DAYS)

latest:  ## Ingest the latest 15-min slot (events + GKG)
	$(BIN)/worldvision gdelt latest --feed events
	$(BIN)/worldvision gdelt latest --feed gkg

sources:  ## Fetch World Bank indicators, UCDP releases and GeoNames cities (needed by dbt-build)
	$(BIN)/worldvision worldbank fetch
	$(BIN)/worldvision ucdp fetch
	$(BIN)/worldvision geonames fetch

seeds-refresh:  ## Regenerate reference seeds (GeoNames, CAMEO, Natural Earth)
	$(BIN)/worldvision reference refresh

dbt-deps:
	$(DBT) deps $(DBT_ARGS)

dbt-build:  ## dbt seed + run + test, then export the serving layer
	mkdir -p $(WORLDVISION_DATA_DIR)/warehouse
	$(DBT) build $(DBT_ARGS)
	$(MAKE) serving

serving:  ## Export dashboard marts to data/serving/*.parquet
	$(BIN)/worldvision serving export

validate:  ## Backtest the instability index against UCDP (needs a built warehouse)
	$(BIN)/python -m validation.backtest

dbt-docs:  ## Generate and serve dbt docs
	$(DBT) docs generate $(DBT_ARGS)
	$(DBT) docs serve $(DBT_ARGS)

# The web app (web/, Node 26 as in web/.nvmrc) reads $(WORLDVISION_DATA_DIR)/serving.
WEB := npm --prefix web

web-setup:  ## Install the web app's dependencies (npm ci)
	$(WEB) ci

web-dev:  ## Web app at http://localhost:5173 on the local serving layer
	$(WEB) run dev

web-lint:  ## ESLint, Prettier and the TypeScript compiler on the web app
	$(WEB) run lint
	$(WEB) run typecheck

web-test:  ## Unit tests of the web app (Vitest)
	$(WEB) test

web-build:  ## Production build of the web app into web/dist
	$(WEB) run build

web-e2e:  ## Browser smoke tests on the serving layer of WORLDVISION_DATA_DIR (Playwright)
	$(WEB) run e2e

fixture-lake:  ## Minimal lake from the test fixtures (for CI)
	$(BIN)/worldvision gdelt load-file --feed events tests/fixtures/20261201210000.export.CSV
	$(BIN)/worldvision gdelt load-file --feed gkg tests/fixtures/20261201210000.gkg.csv
	$(BIN)/worldvision worldbank load-file tests/fixtures/worldbank_indicators.json
	$(BIN)/worldvision ucdp load-file tests/fixtures/GEDEvent_v26_0_10.csv
	$(BIN)/worldvision geonames load-file tests/fixtures/cities1000.txt
	$(BIN)/worldvision headlines load-file tests/fixtures/headline_labels.csv
	$(BIN)/worldvision stories load-file tests/fixtures/story_groups.csv

CI_DATA_DIR := $(CURDIR)/.ci-data

ci:  ## Same steps as GitHub Actions, on an isolated data directory
	rm -rf $(CI_DATA_DIR)
	$(MAKE) lint test fixture-lake dbt-deps dbt-build dbt-parse-aws \
	  web-lint web-test web-build web-e2e WORLDVISION_DATA_DIR=$(CI_DATA_DIR)

up:  ## Start Postgres + Airflow (UI at http://localhost:8080)
	mkdir -p orchestration/logs data
	AIRFLOW_UID=$$(id -u) docker compose up -d --build

down:  ## Stop the containers
	docker compose down

logs:
	docker compose logs -f --tail=100

clean:  ## Delete dbt artifacts (data untouched)
	rm -rf transform/target transform/dbt_packages transform/logs

# --- AWS (phase 3, ADR-0006). Always the worldvision profile, never the default one. ---
TF          := terraform
TF_DIR      := infra/terraform
AWS_PROFILE ?= worldvision
TF_ENV      := AWS_PROFILE=$(AWS_PROFILE)

tf-bootstrap:  ## Create the Terraform state bucket (once; asks before applying)
	$(TF_ENV) $(TF) -chdir=$(TF_DIR)/bootstrap init -input=false
	$(TF_ENV) $(TF) -chdir=$(TF_DIR)/bootstrap apply

tf-init:  ## Connect the platform stack to the state bucket and install providers
	$(TF_ENV) $(TF) -chdir=$(TF_DIR)/bootstrap output -raw backend_config > $(TF_DIR)/platform/backend.hcl
	$(TF_ENV) $(TF) -chdir=$(TF_DIR)/platform init -input=false -backend-config=backend.hcl

tf-plan:  ## Show what tf-apply would change in AWS, and save that plan
	$(TF_ENV) $(TF) -chdir=$(TF_DIR)/platform plan -out=tfplan

tf-apply:  ## Apply exactly the plan saved by tf-plan
	$(TF_ENV) $(TF) -chdir=$(TF_DIR)/platform apply tfplan

diagrams:  ## Redraw the PNGs in docs/diagrams (downloads AWS's icons; needs rsvg-convert)
	$(BIN)/python docs/diagrams/render.py

bronze-schema:  ## Regenerate the Glue bronze table columns that Terraform reads
	$(BIN)/python -m ingestion.catalog > $(TF_DIR)/platform/bronze_tables.json

lake-sync:  ## Upload local bronze files missing from the S3 lake (aws s3 sync)
	bucket=$$($(TF_ENV) $(TF) -chdir=$(TF_DIR)/platform output -raw lake_bucket) && \
	$(TF_ENV) aws s3 sync $(WORLDVISION_DATA_DIR)/lake/bronze s3://$$bucket/bronze \
	  --exclude '*.tmp' --only-show-errors

# dbt on Athena: the lake bucket and the workgroup come from the Terraform outputs. They are
# read first so that a failed lookup (e.g. no network) stops the command instead of
# running it with an error message as the bucket name.
AWS_DBT_ENV = lake=$$($(TF_OUTPUT) lake_bucket) && workgroup=$$($(TF_OUTPUT) athena_workgroup) && \
	$(TF_ENV) WORLDVISION_LAKE_URI=s3://$$lake WORLDVISION_ATHENA_WORKGROUP=$$workgroup

dbt-parse-aws:  ## Render every model for Athena without connecting to AWS (CI runs it)
	WORLDVISION_LAKE_URI=s3://ci-placeholder $(DBT) parse $(DBT_ARGS) --target aws --target-path target/aws-parse

dbt-build-aws:  ## dbt build on Athena from the S3 lake (ARGS='-s fct_events+' to narrow it)
	$(AWS_DBT_ENV) $(DBT) build $(DBT_ARGS) --target aws --target-path target/aws $(ARGS)

parity:  ## Build the fixtures on DuckDB and on Athena, compare every model (ARGS=--help)
	$(AWS_DBT_ENV) $(BIN)/python -m validation.parity $(ARGS)

# The pipeline image is tagged with the commit, plus a timestamp when the tree has changes.
# Tags are immutable in ECR, so an image already pushed for a clean commit is reused.
AWS_IMAGE_TAG ?= $(shell git rev-parse --short HEAD)$(shell git diff --quiet HEAD || date -u +-dirty-%Y%m%d%H%M%S)
TF_OUTPUT = $(TF_ENV) $(TF) -chdir=$(TF_DIR)/platform output -raw

# Hashed assets first, then index.html (which points at them), then the stale assets go.
web-deploy: web-build  ## Upload the web build to its bucket behind CloudFront
	@bucket=$$($(TF_OUTPUT) web_bucket) && \
	$(TF_ENV) aws s3 sync web/dist/assets "s3://$$bucket/assets" --only-show-errors \
	  --cache-control "public, max-age=31536000, immutable" && \
	$(TF_ENV) aws s3 sync web/dist "s3://$$bucket" --only-show-errors \
	  --exclude 'assets/*' --exclude index.html --cache-control "public, max-age=3600" && \
	$(TF_ENV) aws s3 cp web/dist/index.html "s3://$$bucket/index.html" --only-show-errors \
	  --cache-control "no-cache" && \
	$(TF_ENV) aws s3 sync web/dist/assets "s3://$$bucket/assets" --only-show-errors --delete && \
	echo "Deployed: $$($(TF_OUTPUT) web_url)"

aws-image:  ## Build the pipeline image, push it to ECR and record its tag for Terraform
	@repo=$$($(TF_OUTPUT) pipeline_repository_url) && registry=$$($(TF_OUTPUT) pipeline_registry) && \
	if $(TF_ENV) aws ecr describe-images --repository-name worldvision-pipeline \
	     --image-ids imageTag=$(AWS_IMAGE_TAG) >/dev/null 2>&1; then \
	  echo "$(AWS_IMAGE_TAG) is already in ECR"; \
	else \
	  docker build -f orchestration/aws/Dockerfile -t $$repo:$(AWS_IMAGE_TAG) . && \
	  $(TF_ENV) aws ecr get-login-password | docker login --username AWS --password-stdin $$registry && \
	  docker push $$repo:$(AWS_IMAGE_TAG); \
	fi && \
	echo 'pipeline_image_tag = "$(AWS_IMAGE_TAG)"' > $(TF_DIR)/platform/pipeline.auto.tfvars && \
	echo "Recorded $(AWS_IMAGE_TAG) in $(TF_DIR)/platform/pipeline.auto.tfvars: now make tf-plan and tf-apply"

FN    ?= transform
EVENT ?= {"mode": "hourly"}
aws-run:  ## Run a pipeline function now and wait for it (FN=ingest EVENT='{"feed": "gkg"}')
	$(TF_ENV) $(BIN)/python orchestration/aws/invoke.py $(FN) '$(EVENT)'

tf-check:  ## Terraform fmt + validate, without AWS credentials (CI)
	$(TF) fmt -check -recursive $(TF_DIR)
	# A separate data dir: in a stack already connected to its S3 backend, init would
	# load that backend and ask AWS for credentials.
	for stack in bootstrap platform; do \
	  TF_DATA_DIR=.terraform-check $(TF) -chdir=$(TF_DIR)/$$stack init -backend=false -input=false > /dev/null && \
	  TF_DATA_DIR=.terraform-check $(TF) -chdir=$(TF_DIR)/$$stack validate || exit 1; \
	done
