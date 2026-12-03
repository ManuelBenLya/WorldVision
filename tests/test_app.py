"""End-to-end integration test on the fixtures:

fixture → bronze → dbt build → serving layer → Streamlit pages (AppTest).
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import FIXTURES

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
DBT = Path(sys.executable).parent / "dbt"

pytestmark = pytest.mark.skipif(not DBT.exists(), reason="dbt not installed")


@pytest.fixture(scope="module")
def serving_data(tmp_path_factory):
    from ingestion import ucdp, worldbank
    from ingestion.gdelt import core
    from ingestion.gdelt.events import EVENTS
    from ingestion.gdelt.gkg import GKG
    from ingestion.settings import Settings
    from serving.export import export_marts

    data_dir = tmp_path_factory.mktemp("data")
    settings = Settings(data_dir=data_dir)
    core.ingest_file(EVENTS, FIXTURES / "20261201210000.export.CSV", settings)
    core.ingest_file(GKG, FIXTURES / "20261201210000.gkg.csv", settings)
    worldbank.load_file(FIXTURES / "worldbank_indicators.json", settings)
    ucdp.load_file(FIXTURES / "GEDEvent_v26_0_10.csv", settings)
    (data_dir / "warehouse").mkdir()

    env = {**os.environ, "WORLDVISION_DATA_DIR": str(data_dir)}
    # Copy the dbt project to keep the repo's transform/target clean.
    project = data_dir / "transform"
    shutil.copytree(
        ROOT / "transform", project, ignore=shutil.ignore_patterns("target", "logs", ".user.yml")
    )
    if not (project / "dbt_packages").exists():
        subprocess.run([DBT, "deps", "--profiles-dir", "."], cwd=project, env=env, check=True)
    # Twice: the second build takes the incremental path, which has its own SQL.
    for _ in range(2):
        result = subprocess.run(
            [DBT, "build", "--profiles-dir", ".", "--no-use-colors"],
            cwd=project,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout[-3000:]

    manifest = export_marts(settings)
    assert manifest["rows"]["map_stories"] > 0

    old = os.environ.get("WORLDVISION_DATA_DIR")
    os.environ["WORLDVISION_DATA_DIR"] = str(data_dir)
    sys.path.insert(0, str(APP_DIR))
    sys.modules.pop("common", None)  # DATA_DIR is read at import time
    yield data_dir
    sys.path.remove(str(APP_DIR))
    sys.modules.pop("common", None)
    if old is None:
        os.environ.pop("WORLDVISION_DATA_DIR", None)
    else:
        os.environ["WORLDVISION_DATA_DIR"] = old


def _run_page(name: str):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(APP_DIR / "views" / name), default_timeout=30)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_map_page_renders_and_filters(serving_data):
    at = _run_page("live_map.py")
    assert at.title[0].value.startswith("🌍")
    shown_before = at.metric[0].value

    # Picking a story from the top list opens the panel.
    at.button[0].click().run()
    assert not at.exception
    assert any("Read the story" in str(lb.proto.label) for lb in at.get("link_button"))

    # A search with no results empties the map without breaking the page.
    at.text_input[0].set_value("zzz-no-match-zzz").run()
    assert not at.exception
    assert at.metric[0].value == "0"
    assert shown_before != "0"


def test_dashboard_page_renders(serving_data):
    at = _run_page("dashboard.py")
    assert at.title[0].value.startswith("📊")
    assert len(at.metric) == 4


def test_instability_page_renders_without_enough_history(serving_data):
    at = _run_page("instability.py")
    assert at.title[0].value.startswith("📈")
    # One day of fixtures cannot be scored: the page must say so instead of breaking.
    assert at.warning
