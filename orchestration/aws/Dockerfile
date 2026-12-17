# The AWS pipeline image (ADR-0006): ingestion, dbt on Athena, the serving export and the
# news chat (ADR-0014) behind the Lambda handlers in handlers.py. Build and push it with `make aws-image`;
# each function picks its handler with image_config.command (infra/terraform/platform).
# The build context is the repository root, trimmed by /.dockerignore.
# Python 3.12, as in CI and the Airflow image: dbt-athena pins mmh3 < 4.2, which has no
# prebuilt wheels for newer Pythons (and the base image has no compiler).
FROM public.ecr.aws/lambda/python:3.12

# Dependencies first, so a code change reuses this layer.
COPY orchestration/aws/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# The function's filesystem is read-only: dbt packages are installed now, and dbt
# writes its target and logs under /tmp (handlers.py).
COPY transform ${LAMBDA_TASK_ROOT}/transform
RUN cd ${LAMBDA_TASK_ROOT}/transform \
    && WORLDVISION_DATA_DIR=/tmp dbt deps --profiles-dir . --log-path /tmp/dbt-logs \
    && rm -rf /tmp/dbt-logs

COPY ask ${LAMBDA_TASK_ROOT}/ask
COPY enrichment ${LAMBDA_TASK_ROOT}/enrichment
COPY ingestion ${LAMBDA_TASK_ROOT}/ingestion
COPY serving ${LAMBDA_TASK_ROOT}/serving
COPY orchestration/aws/handlers.py ${LAMBDA_TASK_ROOT}/

ENV WORLDVISION_DATA_DIR=/tmp/data \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false \
    HOME=/tmp

CMD ["handlers.ingest"]
