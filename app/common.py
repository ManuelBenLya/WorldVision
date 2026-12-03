"""Utilities shared by the app pages: data, palette and formatting."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import streamlit as st

DATA_DIR = Path(
    os.environ.get("WORLDVISION_DATA_DIR", Path(__file__).resolve().parents[1] / "data")
)
SERVING_DIR = DATA_DIR / "serving"

# --------------------------------------------------------------------------- color
# Reference palette (dataviz skill), validated with validate_palette.js --pairs all:
# a map compares every colour against every other, so the limit is 3 categorical
# colours. The 10 categories collapse into 3 macro groups + "other" in grey.
GROUPS: dict[str, dict] = {
    "conflict": {
        "label": "Conflict (violence, coercion, threats)",
        "light": "#f47230",
        "dark": "#e76624",
    },
    "protest": {"label": "Protests", "light": "#257de0", "dark": "#338ced"},
    "cooperation": {
        "label": "Cooperation and diplomacy",
        "light": "#00b894",
        "dark": "#00a888",
    },
    "other": {"label": "Statements and verbal tension", "light": "#8a8a8a", "dark": "#7a7a7a"},
}

CATEGORY_GROUP: dict[str, str] = {
    "armed_violence": "conflict",
    "coercion": "conflict",
    "threats": "conflict",
    "protest": "protest",
    "diplomacy": "cooperation",
    "material_cooperation": "cooperation",
    "concessions": "cooperation",
    "statements": "other",
    "verbal_tension": "other",
}

# Noisy categories (≈ half of all events) hidden from the map by default.
NOISY_CATEGORIES = ("statements", "verbal_tension")

SURFACE = {"light": "#ffffff", "dark": "#191919"}
INK_SECONDARY = {"light": "#666666", "dark": "#9c9c9c"}

# Sequential blue ramp (100→700) and blue/red diverging poles with neutral grey.
SEQUENTIAL_BLUE = [
    "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e",
]  # fmt: skip
# World choropleths: without an explicit view Plotly may centre the map on the Pacific.
WORLD_VIEW = {
    "projection_rotation": {"lon": 0},
    "center": {"lon": 0, "lat": 0},
    "lonaxis_range": [-180, 180],
    "lataxis_range": [-58, 85],
}

DIVERGING_RED_BLUE = {
    "light": ["#dc3c3d", "#efefef", "#257de0"],
    "dark": ["#eb6263", "#383838", "#338ced"],
}


def theme_mode() -> str:
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except AttributeError:
        return "light"


def group_color(group: str, mode: str) -> str:
    return GROUPS.get(group, GROUPS["other"])[mode]


def hex_to_rgba(hex_color: str, alpha: int = 255) -> list[int]:
    h = hex_color.lstrip("#")
    return [int(h[i : i + 2], 16) for i in (0, 2, 4)] + [alpha]


# --------------------------------------------------------------------------- data


class MissingDataError(RuntimeError):
    pass


@st.cache_data(show_spinner=False, max_entries=16)
def _read_parquet(path: str, mtime: float) -> pd.DataFrame:
    # mtime is part of the cache key: when the export publishes a new file the mtime
    # changes and it reloads without waiting for a TTL. NOTE: it must not start with "_";
    # st.cache_data excludes such parameters from the hash.
    return pq.read_table(path).to_pandas()


def load(name: str) -> pd.DataFrame:
    path = SERVING_DIR / f"{name}.parquet"
    if not path.exists():
        raise MissingDataError(str(path))
    return _read_parquet(str(path), path.stat().st_mtime)


def manifest() -> dict:
    path = SERVING_DIR / "_manifest.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def manifest_mtime() -> float:
    path = SERVING_DIR / "_manifest.json"
    return path.stat().st_mtime if path.exists() else 0.0


def data_until() -> datetime | None:
    value = manifest().get("data_until_utc")
    return datetime.fromisoformat(value) if value else None


def require_data() -> None:
    """Show instructions and stop the page if there is no serving layer yet."""
    if not (SERVING_DIR / "_manifest.json").exists():
        st.warning(
            "There is no data in the serving layer yet. Run:\n\n"
            "```bash\nmake backfill DAYS=7 && make backfill-gkg GKG_DAYS=7 && make dbt-build\n```"
        )
        st.stop()


def freshness_caption() -> str:
    until = data_until()
    if until is None:
        return ""
    return (
        f"Data up to **{until:%d %b %Y %H:%M} UTC** · GDELT publishes every 15 min · "
        "source: [GDELT Project](https://www.gdeltproject.org/)"
    )


def split_names(raw: str | None, limit: int = 6) -> list[str]:
    """'a;b;a;c' → ['A', 'B', 'C'] (deduplicated, order kept)."""
    if not raw:
        return []
    seen: dict[str, None] = {}
    for name in raw.split(";"):
        name = name.strip()
        if name:
            seen.setdefault(name.title(), None)
    return list(seen)[:limit]
