"""The lake writes the same keys to a local directory and to S3 (a local moto server)."""

import uuid
from datetime import UTC, datetime

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import responses
from conftest import SAMPLE_VALID_ROWS

from ingestion.gdelt import core
from ingestion.gdelt.events import EVENTS

KEY = "bronze/things/date=2026-12-01/a.parquet"
SLOT = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def moto_endpoint():
    server_module = pytest.importorskip("moto.server")
    server = server_module.ThreadedMotoServer(ip_address="127.0.0.1", port=0, verbose=False)
    server.start()
    host, port = server.get_host_and_port()
    yield f"{host}:{port}"
    server.stop()


@pytest.fixture
def s3_uri(moto_endpoint, monkeypatch):
    """A fresh bucket on the moto server, reachable without real credentials."""
    boto3 = pytest.importorskip("boto3")
    for var in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SESSION_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    bucket = f"lake-{uuid.uuid4().hex[:12]}"
    boto3.client(
        "s3", endpoint_url=f"http://{moto_endpoint}", region_name="us-east-1"
    ).create_bucket(Bucket=bucket)
    return f"s3://{bucket}?endpoint_override={moto_endpoint}&scheme=http&region=us-east-1"


@pytest.fixture(params=["local", "s3"])
def lake_settings(request, settings):
    if request.param == "local":
        return settings
    return settings.model_copy(update={"lake_uri": request.getfixturevalue("s3_uri")})


def test_write_then_exists_and_list(lake_settings):
    lake = lake_settings.lake
    assert not lake.exists(KEY)
    assert lake.list_names("bronze/things/date=2026-12-01") == set()

    lake.write_parquet(pa.table({"value": ["x", "y"]}), KEY)

    assert lake.exists(KEY)
    assert lake.list_names("bronze/things/date=2026-12-01") == {"a.parquet"}
    assert pq.read_table(lake.path(KEY), filesystem=lake.fs)["value"].to_pylist() == ["x", "y"]


def test_location_names_the_backend(lake_settings):
    location = lake_settings.lake.location(KEY)
    if lake_settings.lake_uri:
        assert location.startswith("s3://lake-") and location.endswith(KEY)
    else:
        assert location == str(lake_settings.lake_dir.resolve() / KEY)


@responses.activate
def test_ingestion_writes_to_the_configured_lake(lake_settings, sample_zip_bytes):
    nxt = SLOT + core.SLOT
    for slot in (SLOT, nxt):
        responses.get(
            core.remote_url(EVENTS, slot, lake_settings.gdelt_base_url), body=sample_zip_bytes
        )

    first = core.ingest_slot(EVENTS, SLOT, lake_settings)
    assert (first.status, first.rows) == ("loaded", SAMPLE_VALID_ROWS)
    assert core.ingest_slot(EVENTS, SLOT, lake_settings).status == "skipped"

    summary = core.summarize(core.ingest_slots(EVENTS, [SLOT, nxt], lake_settings))
    assert (summary["skipped"], summary["loaded"]) == (1, 1)
    assert len(responses.calls) == 2  # the existing slot was never downloaded again
