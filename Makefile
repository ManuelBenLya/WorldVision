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
        serving validate dbt-docs app fixture-lake ci up down logs clean

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

setup:  ## Create the venv, install dependencies and dbt packages
	test -d $(VENV) || python3 -m venv $(VENV)
	$(BIN)/pip install -q --upgrade pip
	$(BIN)/pip install -q -e ".[dev]"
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

sources:  ## Fetch World Bank indicators and UCDP releases (needed by dbt-build)
	$(BIN)/worldvision worldbank fetch
	$(BIN)/worldvision ucdp fetch

seeds-refresh:  ## Regenerate reference seeds (GeoNames, CAMEO)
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

app:  ## Dashboard and map at http://localhost:8501
	$(BIN)/streamlit run app/streamlit_app.py

fixture-lake:  ## Minimal lake from the test fixtures (for CI)
	$(BIN)/worldvision gdelt load-file --feed events tests/fixtures/20261201210000.export.CSV
	$(BIN)/worldvision gdelt load-file --feed gkg tests/fixtures/20261201210000.gkg.csv
	$(BIN)/worldvision worldbank load-file tests/fixtures/worldbank_indicators.json
	$(BIN)/worldvision ucdp load-file tests/fixtures/GEDEvent_v26_0_10.csv

CI_DATA_DIR := $(CURDIR)/.ci-data

ci:  ## Same steps as GitHub Actions, on an isolated data directory
	rm -rf $(CI_DATA_DIR)
	$(MAKE) lint test fixture-lake dbt-deps dbt-build WORLDVISION_DATA_DIR=$(CI_DATA_DIR)

up:  ## Start Postgres + Airflow (UI at http://localhost:8080)
	mkdir -p orchestration/logs data
	AIRFLOW_UID=$$(id -u) docker compose up -d --build

down:  ## Stop the containers
	docker compose down

logs:
	docker compose logs -f --tail=100

clean:  ## Delete dbt artifacts (data untouched)
	rm -rf transform/target transform/dbt_packages transform/logs
