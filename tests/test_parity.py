"""The table comparison behind `make parity` (the Athena half needs AWS and is not tested)."""

import json
from datetime import UTC, datetime

import pyarrow as pa

from validation.parity import compare_tables, kept_relations


def test_identical_tables_match_regardless_of_row_order_and_name_case():
    duck = pa.table({"country": ["ESP", "FRA", None], "events": [3, 1, 2]})
    athena = pa.table({"COUNTRY": [None, "FRA", "ESP"], "EVENTS": [2, 1, 3]})
    assert compare_tables("t", duck, athena).ok


def test_floats_match_within_tolerance_only():
    duck = pa.table({"k": [1, 2], "score": [0.1 + 0.2, float("nan")]})
    close = pa.table({"k": [1, 2], "score": [0.3, None]})
    assert compare_tables("t", duck, close).ok

    far = pa.table({"k": [1, 2], "score": [0.31, None]})
    [problem] = compare_tables("t", duck, far).problems
    assert problem.startswith("score: 1 of 2 rows differ")


def test_timestamps_compare_as_utc_instants_to_the_millisecond():
    instant = datetime(2026, 12, 1, 21, 0, 0, 123456, tzinfo=UTC)
    duck = pa.table({"ingested_at": pa.array([instant], pa.timestamp("us", tz="Europe/Madrid"))})
    athena = pa.table({"ingested_at": pa.array([instant.replace(tzinfo=None)], pa.timestamp("ms"))})
    assert compare_tables("t", duck, athena).ok


def test_lists_compare_by_items_whatever_the_item_is_named():
    # DuckDB names a Parquet list's item "l", Athena "element" (srv_ask_stories).
    def lists(name: str, titles, vectors) -> pa.Table:
        return pa.table(
            {
                "k": [2, 1],
                "titles": pa.array(titles, pa.list_(pa.field(name, pa.string()))),
                "vector": pa.array(vectors, pa.list_(pa.field(name, pa.float32()))),
            }
        )

    duck = lists("l", [["b"], None], [[0.5, 0.25], [1.0]])
    athena = lists("element", [["b"], None], [[0.5, 0.25 + 1e-9], [1.0]])
    assert compare_tables("t", duck, athena).ok

    other = lists("element", [["c"], None], [[0.5, 0.3], [1.0]])
    problems = compare_tables("t", duck, other).problems
    assert [p.split(":")[0] for p in problems] == ["titles", "vector"]


def test_reports_missing_columns_row_counts_and_types():
    duck = pa.table({"a": [1, 2], "b": ["x", "y"]})
    [missing] = compare_tables("t", duck, duck.drop(["b"])).problems
    assert missing.startswith("columns only in DuckDB ['b']")
    [short] = compare_tables("t", duck, duck.slice(0, 1)).problems
    assert short == "2 rows in DuckDB, 1 in Athena"

    as_float = pa.table({"a": [1.0, 2.0], "b": ["x", "y"]})
    [problem] = compare_tables("t", duck, as_float).problems
    assert problem == "a: type int64 in DuckDB, double in Athena"


def test_an_empty_unload_without_columns_matches_an_empty_table():
    duck = pa.table({"story_id": pa.array([], pa.string())})
    assert compare_tables("t", duck, pa.table({})).ok
    [problem] = compare_tables("t", pa.table({"story_id": ["a"]}), pa.table({})).problems
    assert "columns only in DuckDB" in problem


def test_lists_the_models_a_full_refresh_keeps(tmp_path):
    def node(name, resource_type="model", **config):
        return {
            "name": name,
            "resource_type": resource_type,
            "schema": "marts",
            "alias": name,
            "config": config,
        }

    nodes = [
        node("agg_country_daily_news", full_refresh=False),
        node("fct_events", full_refresh=None),
        node("mart_map_stories"),
        node("ref_news_types", resource_type="seed", full_refresh=False),
    ]
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "manifest.json").write_text(
        json.dumps({"nodes": {f"model.x.{n['name']}": n for n in nodes}})
    )
    assert kept_relations(tmp_path, "target") == [("marts", "agg_country_daily_news")]
