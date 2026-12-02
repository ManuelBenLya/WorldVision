#!/bin/bash
# Runs only the first time the Postgres volume is created.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    -- Airflow metadata database with its own user
    CREATE USER airflow WITH PASSWORD '${AIRFLOW_DB_PASSWORD}';
    CREATE DATABASE airflow OWNER airflow;

    -- Project database: pgvector for embeddings (phase 5)
    CREATE EXTENSION IF NOT EXISTS vector;
EOSQL
