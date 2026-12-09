import io
import uuid
import zipfile
from pathlib import Path

import pytest

from ingestion.settings import Settings

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_CSV = FIXTURES / "20261201210000.export.CSV"
SAMPLE_VALID_ROWS = 20  # the fixture also has 1 malformed row


@pytest.fixture
def sample_csv_bytes() -> bytes:
    return SAMPLE_CSV.read_bytes()


@pytest.fixture
def sample_zip_bytes(sample_csv_bytes: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(SAMPLE_CSV.name, sample_csv_bytes)
    return buf.getvalue()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        gdelt_base_url="https://gdelt.test/gdeltv2",
        max_workers=2,
    )


@pytest.fixture(scope="session")
def moto_endpoint():
    """A local S3 (moto) server shared by the tests that need one."""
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
