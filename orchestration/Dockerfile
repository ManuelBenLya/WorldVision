ARG AIRFLOW_VERSION=3.4.0
FROM apache/airflow:${AIRFLOW_VERSION}-python3.12
ARG AIRFLOW_VERSION

# Ingestion dependencies inside the Airflow environment.
# apache-airflow is pinned so pip does not upgrade it while resolving.
COPY orchestration/requirements-airflow.txt /tmp/requirements-airflow.txt
RUN pip install --no-cache-dir "apache-airflow==${AIRFLOW_VERSION}" -r /tmp/requirements-airflow.txt

# dbt in an isolated venv: avoids dependency conflicts with Airflow.
# Same versions as the local environment: the DuckDB file format must match.
RUN python -m venv /home/airflow/dbt-venv \
    && /home/airflow/dbt-venv/bin/pip install --no-cache-dir \
        "dbt-core==1.12.7" "dbt-duckdb==1.11.1" "duckdb==2.0.1"

# Code is mounted as a volume in development (see docker-compose.yml).
ENV PYTHONPATH=/opt/worldvision
