"""Measure the map's story colours against hand labels (ADR-0008).

``story_labels.csv`` holds headlines of two days of the local map window, each labelled
from the headline alone (conflict, protest, cooperation, talk, other, or unknown for a
story with no real headline), without seeing either classification. The rubric:

- conflict: armed conflict, military action, terrorism, political violence, repression;
  arrests, expulsions, raids, bans or sanctions aimed at political actors, foreign
  nationals or armed groups; threats between states. Police work against ordinary crime
  is other, even when someone is killed.
- protest: demonstrations, marches, rallies, strikes, riots and other collective action.
- cooperation: international diplomacy (meetings, visits, talks, agreements), aid
  between countries or to crisis zones, concessions, a peace process with armed groups.
- talk: statements, criticism, appeals, warnings and condemnations without an action;
  domestic politics (bills, parties, budgets, appointments).
- other: company and market news, sport, culture, science, weather, accidents and
  disasters, ordinary crime and court cases, obituaries.

For each labelled day it simulates the map's default view at the end of that day (the
top 750 coloured stories of the last 24 hours, without country-level ones) twice: with
the old rule (the primary event's own category) and with the categories in the
warehouse, and reports how many coloured points have the right colour. Two samples per
day: ``in_union`` stories were drawn uniformly from both maps together, so either map's
share of them is a uniform sample of that map; ``in_random`` ones from the day's 1,500
most important titled stories, for the story-level counts. The ``dev`` day tuned the
rule (its union sample was drawn from an earlier rule's map, so its map figures are only
indicative); the ``test`` day was labelled after the rule was frozen and only measures.

It needs a warehouse built over the labelled days. The figures in ADR-0008 come from one
that ended at 2026-12-04 13:15 UTC (GDELT keeps every slot, so ``worldvision gdelt
backfill`` rebuilds it). Later days move them: a story seen again later takes a later
``last_seen`` and leaves its first day's map. Pass the ``map_window_days`` the warehouse
was built with:

    .venv/bin/python -m validation.story_classification [--window-days 7]
"""

from __future__ import annotations

import argparse
import math
import os
from pathlib import Path

import duckdb

LABELS = Path(__file__).with_name("story_labels.csv")
TOP_N = 750  # TOP_N.default in web/src/map/filters.ts
GROUP = """case
    when {c} in ('armed_violence', 'coercion', 'threats') then 'conflict'
    when {c} = 'protest' then 'protest'
    when {c} in ('diplomacy', 'material_cooperation', 'concessions') then 'cooperation'
    else 'grey' end"""
EVENTS = ("conflict", "protest", "cooperation")


def wilson(right: int, n: int) -> str:
    """Share with its 95% Wilson interval."""
    if n == 0:
        return "n/a"
    p, z = right / n, 1.96
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"{p:.0%} ({right}/{n}, 95% CI {centre - half:.0%} to {centre + half:.0%})"


def prepare(con: duckdb.DuckDBPyConnection, window_days: int) -> None:
    """Every story with its colour under the old rule and under the current one."""
    con.sql(f"""
        create temp view window_events as
        select e.*
        from intermediate.int_events__categorized as e
        where e.date_added
            > (select max(date_added) from marts.fct_events) - interval {window_days} day
          and not e.is_backdated
          and e.action_geo_lat is not null
          and e.action_geo_long is not null
          and e.source_url is not null""")
    # The rule before ADR-0008: the root event with the most coverage decides.
    con.sql("""
        create temp view old_primary as
        select source_url, category_key, action_geo_type
        from (
            select *, row_number() over (
                partition by source_url
                order by is_root_event desc, num_articles desc, num_sources desc, event_id
            ) as event_rank
            from window_events
        )
        where event_rank = 1""")
    con.sql(f"""
        create temp view stories as
        select
            s.story_id, s.title, s.importance, s.last_seen,
            {GROUP.format(c="o.category_key")} as old_colour,
            coalesce(o.action_geo_type, 0) <> 1 as old_precise,
            {GROUP.format(c="s.category_key")} as new_colour,
            s.geo_precision <> 'country' as new_precise
        from marts.mart_map_stories as s
        join old_primary as o
            on s.source_url = o.source_url""")
    con.sql(
        f"create temp view labels as select * from read_csv('{LABELS}') where label <> 'unknown'"
    )


def report_day(con: duckdb.DuckDBPyConnection, day: str, split: str) -> None:
    end = f"timestamp '{day}' + interval 1 day"
    maps = {}
    for side in ("old", "new"):
        maps[side] = con.sql(f"""
            select story_id, {side}_colour as colour from stories
            where last_seen > {end} - interval 1 day and last_seen <= {end}
              and {side}_colour <> 'grey' and {side}_precise
            order by importance desc, story_id
            limit {TOP_N}""").fetchall()
    labels = dict(
        con.sql(f"select story_id, label from labels where day = '{day}' and in_union").fetchall()
    )
    print(f"\n{day} ({split}), default map: {len(labels)} labelled stories from both maps")
    for side, points in maps.items():
        judged = [(colour, labels[sid]) for sid, colour in points if sid in labels]
        right = sum(colour == label for colour, label in judged)
        estimate = len(points) * right / len(judged) if judged else 0
        print(
            f"  {side} map: {len(points)} points, colour right {wilson(right, len(judged))},"
            f" about {estimate:.0f} right points"
        )
        for group in EVENTS:
            sub = [label for colour, label in judged if colour == group]
            print(f"      {group:<12} {wilson(sum(label == group for label in sub), len(sub))}")


def report_stories(con: duckdb.DuckDBPyConnection, day: str, split: str) -> None:
    """Story level, no map: real events that get their own colour."""
    rows = con.sql(f"""
        select l.label, s.old_colour, s.new_colour
        from labels as l join stories as s using (story_id)
        where l.day = '{day}' and l.in_random""").fetchall()
    print(f"\n{day} ({split}), story level: {len(rows)} stories of the day's top 1,500")
    real = [r for r in rows if r[0] in EVENTS]
    for side, i in (("old", 1), ("new", 2)):
        coloured = [r for r in rows if r[i] != "grey"]
        print(
            f"  {side} rule: {len(coloured)} of {len(rows)} stories coloured,"
            f" colour right {wilson(sum(r[0] == r[i] for r in coloured), len(coloured))},"
            f" real events with their colour {sum(r[0] == r[i] for r in real)}/{len(real)}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--window-days", type=int, default=7, help="map_window_days of the build (default 7)"
    )
    args = parser.parse_args()
    warehouse = (
        Path(os.environ.get("WORLDVISION_DATA_DIR", "data")) / "warehouse" / "worldvision.duckdb"
    )
    con = duckdb.connect(str(warehouse), read_only=True)
    prepare(con, args.window_days)
    for day, split in con.sql("select distinct day, split from labels order by split").fetchall():
        report_day(con, str(day), split)
        report_stories(con, str(day), split)


if __name__ == "__main__":
    main()
