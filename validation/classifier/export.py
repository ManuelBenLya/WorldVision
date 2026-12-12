"""Export the stories the candidates classify, from the local warehouse.

Writes to the work folder:

- ``labelled.parquet``: the stories of ``story_labels.csv`` (dev 12-03, test 12-02) with
  Claude's label. A story whose headline changed since it was labelled (its story_id with
  it) keeps its label and its title, but has no events: the actor gate rejects it.
- ``train.parquet``: stories of the training days for a teacher to label: every one with
  an event between political actors (the only stories the gate lets through), then others
  up to ``--train-size``, for the classes it must recognise as grey.
- ``pool-<day>.parquet``: every precise, titled story of the evaluation day's 24 hours,
  the default map's window.

Each story carries the rule's colour, the actor gate per colour, and features for the
students: the colours its headline words vouch for (ref_story_topic_words) and the CAMEO
root codes and quad classes of its representative article's events.

    python -m validation.classifier.export [--eval-day 2026-12-10] [--train-size 30000]
"""

from __future__ import annotations

import argparse
import html

import duckdb

from validation.classifier.common import LABELS, WAREHOUSE, work_file

# Training days: the window's days with headlines, without the dev and test days (12-02,
# 12-03), the first gold day (12-09) and the evaluation day.
TRAIN_DAYS = (
    "2026-11-26",
    "2026-11-27",
    "2026-11-28",
    "2026-11-29",
    "2026-11-30",
    "2026-12-01",
    "2026-12-04",
)

GROUP = """case
    when {c} in ('armed_violence', 'coercion', 'threats') then 'conflict'
    when {c} = 'protest' then 'protest'
    when {c} in ('diplomacy', 'material_cooperation', 'concessions') then 'cooperation'
    else 'grey' end"""

# The actor test of int_map__articles.event_support, without the headline half.
ACTORS = """case
    when e.category_key = 'protest'
        then e.actor1_code is not null and coalesce(e.actor1_type1_code, '') not in ('BUS', 'MNC')
    when e.actor1_code is null or e.actor2_code is null then false
    when e.actor1_country_code <> e.actor2_country_code then true
    when e.actor1_code like 'IGO%'
        then e.actor2_country_code is not null or e.actor2_code like 'IGO%'
    when e.actor2_code like 'IGO%' then e.actor1_country_code is not null
    when e.category_key in ('armed_violence', 'coercion')
        then e.actor1_type1_code in ('MIL', 'REB', 'INS', 'SEP', 'UAF', 'RAD')
            or e.actor2_type1_code in ('MIL', 'REB', 'INS', 'SEP', 'UAF', 'RAD')
    else false
end"""

# The headline in int_map__articles' story_key form, padded so that words match whole.
HEADLINE = r"""' ' || trim(regexp_replace(
    lower(regexp_replace(s.title, '\s+[|\-\x{2013}\x{2014}]\s+[^|\-\x{2013}\x{2014}]{1,40}$', '')),
    '[^a-z0-9]+', ' ', 'g'
)) || ' '"""


def stories(con: duckdb.DuckDBPyConnection) -> None:
    """Temp table `stories`: every titled story of the window, with its features."""
    con.sql(f"""
        create temp table stories as
        with s as (
            select * from marts.mart_map_stories where has_title
        ),
        events as (
            select e.source_url, {GROUP.format(c="e.category_key")} as colour,
                {ACTORS} as political, e.event_root_code, e.quad_class
            from intermediate.int_events__categorized as e
            where not e.is_backdated and e.action_geo_lat is not null
                and e.source_url in (select source_url from s)
        ),
        support as (
            select source_url,
                bool_or(colour = 'conflict' and political) as actors_conflict,
                bool_or(colour = 'protest' and political) as actors_protest,
                bool_or(colour = 'cooperation' and political) as actors_cooperation,
                list_distinct(list(event_root_code)) as root_codes,
                list_distinct(list(quad_class)) as quad_classes
            from events group by 1
        ),
        lexicon as (
            select s.story_id,
                bool_or({GROUP.format(c="tc.category_key")} = 'conflict') as words_conflict,
                bool_or({GROUP.format(c="tc.category_key")} = 'protest') as words_protest,
                bool_or({GROUP.format(c="tc.category_key")} = 'cooperation') as words_cooperation
            from s
            join reference.ref_story_topic_words as w
                on strpos({HEADLINE}, ' ' || w.word || ' ') > 0
            join reference.ref_story_topic_categories as tc on w.topic_key = tc.topic_key
            group by 1
        )
        select s.story_id, s.title, s.source_name, s.importance, s.last_seen,
            cast(s.last_seen as date) as day,
            s.geo_precision <> 'country' as precise,
            {GROUP.format(c="s.category_key")} as rule_colour,
            coalesce(p.actors_conflict, false) as actors_conflict,
            coalesce(p.actors_protest, false) as actors_protest,
            coalesce(p.actors_cooperation, false) as actors_cooperation,
            coalesce(x.words_conflict, false) as words_conflict,
            coalesce(x.words_protest, false) as words_protest,
            coalesce(x.words_cooperation, false) as words_cooperation,
            coalesce(p.root_codes, []) as root_codes,
            coalesce(p.quad_classes, []) as quad_classes
        from s
        left join support as p on s.source_url = p.source_url
        left join lexicon as x on s.story_id = x.story_id""")


def export(eval_day: str, train_size: int) -> None:
    con = duckdb.connect(str(WAREHOUSE), read_only=True)
    con.create_function("unescape", html.unescape, ["VARCHAR"], "VARCHAR")
    stories(con)
    con.sql(f"""copy (
        select l.story_id, l.day as labelled_day, l.split, l.label,
            coalesce(s.title, unescape(l.title)) as title,
            s.* exclude (story_id, title),
            s.story_id is null as missing
        from read_csv('{LABELS}') as l left join stories as s using (story_id)
        where l.label <> 'unknown'
    ) to '{work_file("labelled.parquet")}'""")
    days = ", ".join(f"date '{d}'" for d in TRAIN_DAYS)
    con.sql(f"""copy (
        select * exclude (supported) from (
            select *, actors_conflict or actors_protest or actors_cooperation as supported
            from stories
            where precise and day in ({days})
                and story_id not in (select story_id from read_csv('{LABELS}'))
        )
        order by supported desc, hash(story_id)
        limit {train_size}
    ) to '{work_file("train.parquet")}'""")
    end = con.sql(f"select max(last_seen) from stories where day = date '{eval_day}'").fetchall()[
        0
    ][0]
    con.sql(f"""copy (
        select * from stories
        where precise and last_seen > timestamp '{end}' - interval 1 day
            and last_seen <= timestamp '{end}'
        order by importance desc, story_id
    ) to '{work_file(f"pool-{eval_day}.parquet")}'""")
    print(f"evaluation window ends {end}")
    for name in ("labelled", "train", f"pool-{eval_day}"):
        n, coloured, supported = con.sql(f"""
            select count(*), count(*) filter (where rule_colour <> 'grey'),
                count(*) filter (where actors_conflict or actors_protest or actors_cooperation)
            from '{work_file(name + ".parquet")}'""").fetchall()[0]
        print(
            f"{name:<18} {n:>6} stories, {coloured:>5} coloured by the rule, "
            f"{supported:>5} with an event between political actors"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--eval-day", default="2026-12-10")
    parser.add_argument("--train-size", type=int, default=30_000)
    args = parser.parse_args()
    export(args.eval_day, args.train_size)


if __name__ == "__main__":
    main()
