import io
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
