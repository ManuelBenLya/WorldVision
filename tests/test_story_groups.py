"""Map stories about the same event, grouped by their headlines' vectors
(enrichment/story_groups.py, ADR-0012), with Bedrock replaced by a fake client."""

import io
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest
from conftest import FIXTURES

from enrichment import story_groups
from enrichment.story_groups import (
    DIMENSIONS,
    Embedder,
    Grouped,
    assign_groups,
    group_pending,
    load_grouped,
    parse_time,
)
from ingestion.lake import open_lake

NOW = datetime(2026, 12, 14, 10, 25, tzinfo=UTC)


def at_angle(degrees: float) -> np.ndarray:
    """A unit vector in the plane of the first two dimensions: the cosine of two of them
    is the cosine of the angle between them."""
    vector = np.zeros(DIMENSIONS, np.float32)
    vector[0], vector[1] = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return vector


A, B, C = at_angle(0), at_angle(45.6), at_angle(80)  # A·B 0.70, B·C 0.83, A·C 0.17
FAR = at_angle(150)  # unlike all three


class FakeTitan:
    """Returns the vector of each headline from `vectors`, keyed by its text."""

    def __init__(self, vectors, fail=False):
        self.vectors, self.fail = vectors, fail
        self.requests = []

    def invoke_model(self, modelId, body):
        request = json.loads(body)
        self.requests.append((modelId, request))
        if self.fail:
            raise RuntimeError("ThrottlingException")
        payload = {
            "embedding": self.vectors[request["inputText"]].tolist(),
            "inputTextTokenCount": len(request["inputText"].split()),
        }
        return {"body": io.BytesIO(json.dumps(payload).encode())}


def embedder(vectors, **kwargs) -> Embedder:
    return Embedder(client=FakeTitan(vectors, **kwargs), max_usd=1.0, requests_per_second=0)


def hours(n: float) -> datetime:
    return NOW + timedelta(hours=n)


def test_a_story_joins_the_group_of_its_most_similar_story():
    assigned = assign_groups([("a", hours(0), A), ("b", hours(1), B)], Grouped.empty())

    assert assigned == [("a", "a", None), ("b", "a", pytest.approx(0.70, abs=0.01))]


def test_a_chain_of_similar_headlines_stops_where_it_drifts_from_the_first_story():
    # C is like B (0.83) but not like A, which started the group (0.17).
    assigned = assign_groups(
        [("a", hours(0), A), ("b", hours(1), B), ("c", hours(2), C)], Grouped.empty()
    )

    assert [group for _, group, _ in assigned] == ["a", "a", "c"]


def test_stories_are_taken_in_the_order_they_appeared():
    assigned = assign_groups([("b", hours(1), B), ("a", hours(0), A)], Grouped.empty())

    assert [(key, group) for key, group, _ in assigned] == [("a", "a"), ("b", "a")]


def test_a_group_ends_two_days_after_its_first_story():
    assigned = assign_groups([("a", hours(0), A), ("again", hours(49), A)], Grouped.empty())

    assert [group for _, group, _ in assigned] == ["a", "again"]


def test_new_stories_join_groups_of_earlier_runs():
    known = Grouped(["a", "b"], ["a", "a"], np.array([hours(0).timestamp()] * 2), np.stack([A, B]))

    assert assign_groups([("b2", hours(3), B)], known) == [("b2", "a", pytest.approx(1.0))]


def test_a_group_whose_first_story_was_not_loaded_takes_no_one():
    # b's group started with a story the run did not load (older files).
    known = Grouped(["b"], ["older"], np.array([hours(0).timestamp()]), np.stack([B]))

    assert assign_groups([("b2", hours(1), B)], known) == [("b2", "b2", None)]


def test_the_spend_cap_stops_before_the_call_that_could_pass_it():
    titan = FakeTitan({"A strike": A})
    capped = Embedder(client=titan, max_usd=1e-9, requests_per_second=0)

    assert capped.embed(["A strike"]) == [None]
    assert capped.capped and titan.requests == [] and capped.usd == 0


def test_a_failing_model_is_logged_and_the_run_stops_asking():
    failing = embedder({}, fail=True)

    assert failing.embed(["x"] * 30) == [None] * 30
    assert failing.errors == story_groups.MAX_ERRORS and failing.usd == 0


def test_calls_ask_for_unit_vectors_and_cost_their_tokens():
    titan = FakeTitan({"Two words": A})
    one = Embedder(client=titan, max_usd=1.0, requests_per_second=0)

    [vector] = one.embed(["Two words"])

    assert np.array_equal(vector, A)
    assert titan.requests == [
        (story_groups.MODEL_ID, {"inputText": "Two words", "dimensions": 512, "normalize": True})
    ]
    assert one.usd == pytest.approx(2 * 0.02 / 1e6) and one.calls == 1


def test_groups_are_written_with_their_vectors_and_read_back_by_the_next_run(tmp_path: Path):
    lake = open_lake(str(tmp_path))
    vectors = {"Blast hits factory": A, "Factory blast kills 11": B, "Pope names cardinals": FAR}
    pending = [
        ("blast hits factory", "Blast hits factory", "2026-12-14 08:00:00.000 UTC"),
        ("pope names cardinals", "Pope names cardinals", datetime(2026, 12, 14, 8, 30)),
    ]

    first = group_pending(pending, lake, embedder(vectors), now=NOW)

    assert (first["grouped"], first["joined"], first["compared_with"]) == (2, 0, 0)
    path = tmp_path / "bronze/story_groups/date=2026-12-14/20261214102500.parquet"
    assert first["file"] == str(path)
    table = pq.read_table(path)
    assert table.column_names == [*story_groups.COLUMNS, "embedding", "_ingested_at"]
    row = table.to_pylist()[0]
    assert row["first_seen"] == "2026-12-14T08:00:00+00:00" and row["similarity"] is None
    assert row["model"] == story_groups.MODEL_ID and len(row["embedding"]) == DIMENSIONS

    later = NOW + timedelta(hours=1)
    pending = [("factory blast kills 11", "Factory blast kills 11", "2026-12-14 09:40:00.000 UTC")]
    second = group_pending(pending, lake, embedder(vectors), now=later)

    assert (second["joined"], second["compared_with"]) == (1, 2)
    [row] = pq.read_table(second["file"]).to_pylist()
    assert (row["group_key"], row["similarity"]) == ("blast hits factory", "0.6997")


def test_runs_compare_with_the_last_days_only_and_keep_the_first_group(tmp_path: Path):
    lake = open_lake(str(tmp_path))
    old = NOW - timedelta(days=3)
    story_groups.write_groups(lake, [("a", "A", "a", None, old, A)], "m", old)
    story_groups.write_groups(lake, [("b", "B", "b", None, hours(-2), B)], "m", hours(-2))
    story_groups.write_groups(lake, [("b", "B", "x", 0.9, hours(-1), B)], "m", hours(-1))

    known = load_grouped(lake, NOW, NOW - timedelta(days=5), NOW)

    assert (known.keys, known.groups) == (["b"], ["b"])
    # Only the stories that first appeared in the range the run compares with.
    assert load_grouped(lake, NOW, hours(-1.5), NOW).keys == []


def test_fixtures_load_without_vectors_and_are_not_compared_with(settings):
    story_groups.load_file(FIXTURES / "story_groups.csv", settings.lake, now=NOW)

    assert load_grouped(settings.lake, NOW, NOW - timedelta(days=30), NOW).keys == []
    [path] = (settings.lake_dir / "bronze/story_groups").rglob("*.parquet")
    groups = {row["story_key"][:5]: row["group_key"][:5] for row in pq.read_table(path).to_pylist()}
    assert groups == {"house": "house", "judge": "house", "nato ": "nato "}


def test_nothing_is_written_when_nothing_was_grouped(tmp_path: Path):
    lake = open_lake(str(tmp_path))

    assert group_pending([], lake, embedder({}), now=NOW)["file"] is None
    assert not (tmp_path / "bronze").exists()


@pytest.mark.parametrize(
    "value",
    ["2026-12-14 10:25:00.000 UTC", "2026-12-14T10:25:00+00:00", datetime(2026, 12, 14, 10, 25)],
)
def test_first_seen_is_read_from_athena_duckdb_and_the_csv_alike(value):
    assert parse_time(value) == NOW
