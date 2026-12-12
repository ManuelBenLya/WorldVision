"""Paths, classes and prediction files shared by the classifier comparison."""

from __future__ import annotations

import os
from pathlib import Path

import duckdb

REPO = Path(__file__).resolve().parents[2]
WAREHOUSE = REPO / "data" / "warehouse" / "worldvision.duckdb"
LABELS = REPO / "validation" / "story_labels.csv"
GOLD = REPO / "validation" / "story_labels_gold.csv"
RUBRIC = Path(__file__).with_name("RUBRIC.md")
WORK = Path(
    os.environ.get("WORLDVISION_CLASSIFIER_WORK", Path.home() / ".cache/worldvision-bakeoff/work")
)
PRED = WORK / "pred"

CLASSES = ("conflict", "protest", "cooperation", "talk", "other")
COLOURS = ("conflict", "protest", "cooperation")

# A predicted colour counts only if the story has an event of that colour between
# political actors (the actor half of int_map__articles.event_support).
ACTOR_GATE = (
    "case {p}.cls when 'conflict' then {s}.actors_conflict "
    "when 'protest' then {s}.actors_protest "
    "when 'cooperation' then {s}.actors_cooperation else false end"
)


def work_file(name: str) -> Path:
    WORK.mkdir(parents=True, exist_ok=True)
    return WORK / name


def prediction_file(name: str, part: str) -> Path:
    PRED.mkdir(parents=True, exist_ok=True)
    return PRED / f"{name}.{part}.parquet"


def save_predictions(name: str, part: str, rows: list[tuple[str, str, float]]) -> Path:
    """rows: (story_id, class, score); score is the class probability, or 1/0 for an LLM
    answer that was / was not parsed."""
    path = prediction_file(name, part)
    con = duckdb.connect()
    con.execute("create table t (story_id varchar, cls varchar, score double)")
    con.executemany("insert into t values (?, ?, ?)", rows)
    # A story labelled on two days appears twice in `labelled`: one prediction per story.
    con.execute(f"copy (select distinct on (story_id) * from t order by story_id) to '{path}'")
    return path
