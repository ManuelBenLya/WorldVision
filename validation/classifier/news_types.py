"""Round 3 (ADR-0011): news types and places read from the headline.

Each candidate is a model on Bedrock running the pipeline's own prompt and code
(``enrichment.headlines``): for every headline a news type (three colour the map) and the
country where the story happens. They are compared with the word list (ADR-0008) and with
the colour classifier of ADR-0009 (H1, run by ``teacher.py``), on one day of the cloud
map, against labels written blind.

    python -m validation.classifier.news_types export --day 2026-12-11      # Athena, AWS_PROFILE
    python -m validation.classifier.news_types label --day 2026-12-11 --model gpt-oss-120b-flex
    python -m validation.classifier.teacher --model gpt-oss-120b --part r3-pool-2026-12-11 \\
        --supported                                                       # H1, for comparison
    python -m validation.classifier.news_types sample --day 2026-12-11 --candidates ...
    python -m validation.classifier.news_types report --day 2026-12-11 --candidates ...

A candidate is ``name=<prediction stem>``: ``oss120=r3-gpt-oss-120b-flex``, or for H1
``h1=teacher-gpt-oss-120b.r3-pool-2026-12-11-supported``. The word list is always
included as ``rule``.

- ``sample``: the default colour map of each candidate (the 750 most important coloured
  stories of the day's 24 hours, with and without the actor gate), then 150 stories drawn
  uniformly from the union of those maps and 250 from the day's 1,500 most important
  stories (what a map of every type shows). It writes the headlines to label, shuffled and
  without any prediction.
- ``report``: type accuracy and place accuracy on the random part; colour precision of
  each map on the union part (Wilson 95% intervals); cost and time per 1,000 headlines;
  a paired bootstrap of type accuracy against the first candidate.

Gold labels: ``validation/story_types_gold.csv`` (``country``: an ISO-3 code, several
separated by ``|`` when the headline fits more than one; ``none`` when the headline does
not say where it happens, ``global`` when it happens nowhere in particular).
"""

from __future__ import annotations

import argparse
import json
import math
import random
import time

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from enrichment.headlines import COLOURED_TYPES, MODELS, HeadlineClassifier
from validation.classifier.common import PRED, REPO, work_file
from validation.classifier.teacher import Ledger

GOLD_TYPES = REPO / "validation" / "story_types_gold.csv"
TOP_N = 750
UNION_SAMPLE, RANDOM_SAMPLE, RANDOM_TOP = 150, 250, 1500

RULE_GROUP = {
    "armed_violence": "conflict",
    "coercion": "conflict",
    "threats": "conflict",
    "protest": "protest",
    "diplomacy": "cooperation",
    "material_cooperation": "cooperation",
    "concessions": "cooperation",
}


def pool_file(day: str):
    return work_file(f"r3-pool-{day}.parquet")


def wilson(right: int, n: int) -> str:
    if n == 0:
        return "n/a"
    p, z = right / n, 1.96
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"{p:.0%} ({right}/{n}, {centre - half:.0%}-{centre + half:.0%})"


def export(day: str) -> None:
    """Every titled story whose last article is in the 24 hours ending at the day's last
    story, with what the map knows about it today."""
    import boto3

    from serving.athena import Athena

    athena = Athena("worldvision", boto3.client("athena", region_name="eu-west-1"))
    end = athena.scalar(
        f"select max(last_seen) from marts.mart_map_stories "
        f"where cast(last_seen as date) = date '{day}'"
    )
    rows = athena.rows(f"""
        with s as (
            select m.story_id, m.title, m.source_name, m.importance, m.source_url,
                a.category_key as rule_category, a.action_country_iso3 as gdelt_country
            from marts.mart_map_stories as m
            join intermediate.int_map__articles as a on a.source_url = m.source_url
            where m.has_title
                and m.last_seen > timestamp '{end}' - interval '1' day
                and m.last_seen <= timestamp '{end}'
        ),
        candidates as (
            select source_url, array_join(array_agg(colour), ',') as colours
            from intermediate.int_map__article_candidates
            where source_url in (select source_url from s)
            group by 1
        ),
        places as (
            select source_url, array_join(array_agg(distinct action_country_iso3), ',') as countries
            from marts.fct_events
            where date_added_day >= date '{day}' - interval '3' day
                and not is_backdated and action_geo_lat is not null
                and action_country_iso3 is not null
                and source_url in (select source_url from s)
            group by 1
        )
        select s.story_id, s.title, s.source_name, cast(s.importance as varchar),
            s.rule_category, s.gdelt_country, c.colours, p.countries
        from s
        left join candidates as c on s.source_url = c.source_url
        left join places as p on s.source_url = p.source_url""")
    colours = [set((r[6] or "").split(",")) for r in rows]
    table = pa.table(
        {
            "story_id": [r[0] for r in rows],
            "title": [r[1] for r in rows],
            "source_name": [r[2] for r in rows],
            "importance": [float(r[3]) for r in rows],
            "rule_colour": [RULE_GROUP.get(r[4] or "", "grey") for r in rows],
            "gdelt_country": [r[5] for r in rows],
            "actors_conflict": ["conflict" in c for c in colours],
            "actors_protest": ["protest" in c for c in colours],
            "actors_cooperation": ["cooperation" in c for c in colours],
            "event_countries": [(r[7] or "").split(",") if r[7] else [] for r in rows],
        }
    )
    pq.write_table(table, pool_file(day))
    print(f"{day}: window ends {end}, {table.num_rows} titled stories -> {pool_file(day)}")


def label(day: str, name: str, cap: float, workers: int, limit: int | None, tag: str) -> None:
    rows = duckdb.sql(f"""select story_id, title from '{pool_file(day)}'
        order by hash(story_id) {f"limit {limit}" if limit else ""}""").fetchall()
    ledger = Ledger(cap)
    classifier = HeadlineClassifier(MODELS[name], max_usd=cap - ledger.data["usd"], workers=workers)
    start = time.perf_counter()
    got = classifier.classify(rows)
    seconds = time.perf_counter() - start
    ledger.add(f"{tag}-{name}", classifier.usd)
    stem = f"{tag}-{name}" + (f"-{limit}" if limit else "")
    PRED.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "story_id": [s for s, _ in rows],
                "news_type": [got[s].news_type if s in got else None for s, _ in rows],
                "country": [got[s].place if s in got else None for s, _ in rows],
                "city": [got[s].city if s in got else None for s, _ in rows],
                "region": [got[s].region if s in got else None for s, _ in rows],
            }
        ),
        PRED / f"{stem}.{day}.parquet",
    )
    stats = {
        "model": name,
        "headlines": len(rows),
        "answered": len(got),
        "calls": classifier.calls,
        "failed_calls": classifier.errors,
        "capped": classifier.capped,
        "usd": classifier.usd,
        "seconds": seconds,
    }
    work_file(f"{stem}.{day}.stats.json").write_text(json.dumps(stats, indent=1))
    print(
        f"{name}: {len(got)}/{len(rows)} answered in {seconds:.0f} s, {classifier.errors} failed "
        f"calls, ${classifier.usd:.4f} (${1000 * classifier.usd / max(len(rows), 1):.4f} per "
        f"1,000); total spend ${ledger.data['usd']:.4f}"
    )


def load(con: duckdb.DuckDBPyConnection, day: str, candidates: dict[str, str]) -> None:
    """Table `stories`: the pool, plus per candidate its type and country (round 3) or
    class (H1), and its map colour with the actor gate on every colour (gated), on
    cooperation only (coop_gated, what mart_map_stories does) and without it (ungated). A
    story a candidate did not answer keeps the word list's colour, as in the pipeline."""
    con.sql(f"create or replace temp table stories as select * from '{pool_file(day)}'")
    gate = (
        "case {c} when 'conflict' then actors_conflict when 'protest' then actors_protest "
        "when 'cooperation' then actors_cooperation else false end"
    )
    for name, stem in candidates.items():
        path = PRED / (stem + ("" if stem.startswith("teacher-") else f".{day}") + ".parquet")
        if stem.startswith("teacher-"):  # H1: a colour class for supported stories only
            con.sql(f"""create or replace temp table stories as
                select s.*, p.cls as {name}_type, cast(null as varchar) as {name}_country
                from stories as s left join '{path}' as p using (story_id)""")
        else:
            con.sql(f"""create or replace temp table stories as
                select s.*, p.news_type as {name}_type, p.country as {name}_country
                from stories as s left join '{path}' as p using (story_id)""")
        coloured = f"{name}_type in {COLOURED_TYPES}"
        con.sql(f"""create or replace temp table stories as select *,
            case when {name}_type is null then rule_colour
                when {coloured} and {gate.format(c=name + "_type")} then {name}_type
                else 'grey' end as {name}_gated,
            case when {name}_type is null then rule_colour
                when {name}_type in ('conflict', 'protest') then {name}_type
                when {name}_type = 'cooperation' and actors_cooperation then {name}_type
                else 'grey' end as {name}_coop_gated,
            case when {name}_type is null then rule_colour
                when {coloured} then {name}_type else 'grey' end as {name}_ungated
            from stories""")


def maps(con: duckdb.DuckDBPyConnection, candidates: dict[str, str]) -> list[str]:
    """Views map_<variant>: the default colour map of each variant."""
    variants = ["rule"]
    con.sql(
        "create or replace temp view map_rule as select story_id, rule_colour as colour "
        f"from stories where rule_colour <> 'grey' order by importance desc, story_id "
        f"limit {TOP_N}"
    )
    for name, stem in candidates.items():
        gates = ("gated",) if stem.startswith("teacher-") else ("gated", "coop_gated", "ungated")
        for gate in gates:
            variant = f"{name}_{gate}"
            con.sql(f"""create or replace temp view map_{variant} as
                select story_id, {variant} as colour from stories where {variant} <> 'grey'
                order by importance desc, story_id limit {TOP_N}""")
            variants.append(variant)
    return variants


def sample(day: str, candidates: dict[str, str]) -> None:
    con = duckdb.connect()
    load(con, day, candidates)
    variants = maps(con, candidates)
    rng = random.Random(f"r3-{day}")
    union = sorted(
        {s for v in variants for (s,) in con.sql(f"select story_id from map_{v}").fetchall()}
    )
    top = [
        s
        for (s,) in con.sql(
            f"select story_id from stories order by importance desc, story_id limit {RANDOM_TOP}"
        ).fetchall()
    ]
    in_union = set(rng.sample(union, UNION_SAMPLE))
    in_random = set(rng.sample(top, RANDOM_SAMPLE))
    design = sorted(in_union | in_random)
    pq.write_table(
        pa.table(
            {
                "story_id": design,
                "in_union": [s in in_union for s in design],
                "in_random": [s in in_random for s in design],
            }
        ),
        work_file(f"r3-gold-{day}-design.parquet"),
    )
    rows = con.execute(
        "select story_id, source_name, title from stories "
        "where story_id in (select unnest(?::varchar[]))",
        [design],
    ).fetchall()
    rng.shuffle(rows)
    blind = [{"story_id": s, "source": o, "title": t} for s, o, t in rows]
    path = work_file(f"r3-gold-{day}-blind.json")
    path.write_text(json.dumps(blind, indent=0, ensure_ascii=False))
    print(f"union of the maps {len(union)}; {len(design)} stories to label -> {path}")


def report(day: str, candidates: dict[str, str], draws: int = 10_000) -> None:
    con = duckdb.connect()
    load(con, day, candidates)
    variants = maps(con, candidates)
    con.sql(f"""create temp table gold as
        select d.*, g.news_type as gold_type, g.country as gold_country,
            case when g.news_type in {COLOURED_TYPES} then g.news_type else 'grey' end
                as gold_colour
        from '{work_file(f"r3-gold-{day}-design.parquet")}' as d
        join read_csv('{GOLD_TYPES}', all_varchar = true) as g using (story_id)
        where g.day = '{day}'""")
    print(f"{day}: {con.sql('select count(*) from gold').fetchall()[0][0]} gold labels\n")
    types = [n for n, stem in candidates.items() if not stem.startswith("teacher-")]

    print("Type, random sample of the day's most important stories (unanswered = wrong):")
    random_rows = con.sql(
        "select g.gold_type, g.gold_country, s.* from gold as g join stories as s "
        "using (story_id) where g.in_random"
    ).df()
    for name in types:
        right = int((random_rows[f"{name}_type"] == random_rows["gold_type"]).sum())
        print(f"  {name:<12} {wilson(right, len(random_rows))}")

    print(
        "\nColour on that sample, as a map of every type shows it: the coloured dots that are "
        "right,\nand the stories of a coloured type that get their colour:"
    )
    for variant in variants:
        colour = random_rows["rule_colour"] if variant == "rule" else random_rows[variant]
        gold = random_rows["gold_type"].where(random_rows["gold_type"].isin(COLOURED_TYPES), "grey")
        real, right, dots = gold != "grey", colour == gold, colour != "grey"
        print(
            f"  {variant:<16} dots right {wilson(int((right & dots).sum()), int(dots.sum())):<20} "
            f"coloured stories found {wilson(int((right & real).sum()), int(real.sum()))}"
        )

    print("\nPlace, same sample, stories whose headline names a country:")
    placed = random_rows[~random_rows["gold_country"].isin(["none", "global"])]
    placed = placed.to_dict("records")

    def fits(country, gold: str) -> bool:
        return isinstance(country, str) and country in gold.split("|")

    gdelt = sum(fits(r["gdelt_country"], r["gold_country"]) for r in placed)
    print(f"  {'GDELT event':<12} {wilson(gdelt, len(placed))}")
    for name in types:
        said = sum(fits(r[f"{name}_country"], r["gold_country"]) for r in placed)
        # The map point: the model's country, or GDELT's when it answered none.
        final = sum(
            fits(r[f"{name}_country"] or r["gdelt_country"], r["gold_country"]) for r in placed
        )
        with_event = sum(r[f"{name}_country"] in list(r["event_countries"]) for r in placed)
        print(
            f"  {name:<12} its country {wilson(said, len(placed)):<20} map point "
            f"{wilson(final, len(placed)):<20} with a GDELT event there {with_event}"
        )
    for kind in ("none", "global"):
        rows = random_rows[random_rows["gold_country"] == kind]
        for name in types:
            said = rows[f"{name}_country"]
            none, world = int(said.isna().sum()), int((said == "global").sum())
            print(
                f"  {name:<12} gold {kind:<6} ({len(rows)}): answered none {none}, "
                f"global {world}, a country {len(rows) - none - world}"
            )

    print("\nDefault colour map (750 most important coloured stories), union sample:")
    union = con.sql("select story_id, gold_colour from gold where in_union").fetchall()
    gold_colour = dict(union)
    for variant in variants:
        on_map = dict(con.sql(f"select story_id, colour from map_{variant}").fetchall())
        judged = [s for s in gold_colour if s in on_map]
        right = sum(on_map[s] == gold_colour[s] for s in judged)
        n = len(judged)
        print(
            f"  {variant:<16} {len(on_map):>4} points, right {wilson(right, n):<20} "
            f"~{len(on_map) * right / n if n else 0:.0f} right points"
        )

    print("\nCost and time:")
    for name, stem in candidates.items():
        stats_path = work_file(f"{stem}.{day}.stats.json")
        if stats_path.exists():
            st = json.loads(stats_path.read_text())
            per = 1000 / max(st["headlines"], 1)
            print(
                f"  {name:<12} ${st['usd'] * per:.4f} and {st['seconds'] * per:.0f} s per 1,000 "
                f"headlines; answered {st['answered']}/{st['headlines']}, "
                f"{st['failed_calls']} failed calls"
            )

    if len(types) > 1:
        rng = random.Random(20261213)
        ref = types[0]
        hits = {n: (random_rows[f"{n}_type"] == random_rows["gold_type"]).tolist() for n in types}
        print(f"\nPaired bootstrap of type accuracy against {ref} (95% interval):")
        idx = list(range(len(random_rows)))
        for name in types[1:]:
            diffs = []
            for _ in range(draws):
                draw = [rng.choice(idx) for _ in idx]
                diffs.append(sum(hits[name][i] - hits[ref][i] for i in draw) / len(draw))
            diffs.sort()
            print(
                f"  {name:<12} {diffs[len(diffs) // 2]:+.1%} "
                f"({diffs[int(0.025 * draws)]:+.1%} to {diffs[int(0.975 * draws) - 1]:+.1%})"
            )

    print(
        "\nGold types:",
        dict(con.sql("select gold_type, count(*) from gold group by 1 order by 2 desc").fetchall()),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("export")
    p.add_argument("--day", required=True)
    p = sub.add_parser("label")
    p.add_argument("--day", required=True)
    p.add_argument("--model", choices=sorted(MODELS), required=True)
    p.add_argument("--cap", type=float, default=3.0, help="total Bedrock spend, dollars")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--limit", type=int, help="first N stories only (a probe)")
    p.add_argument("--tag", default="r3", help="prefix of the prediction files (prompt version)")
    for name in ("sample", "report"):
        p = sub.add_parser(name)
        p.add_argument("--day", required=True)
        p.add_argument("--candidates", nargs="+", required=True)
    args = parser.parse_args()
    if args.command == "export":
        export(args.day)
    elif args.command == "label":
        label(args.day, args.model, args.cap, args.workers, args.limit, args.tag)
    else:
        candidates = dict(item.split("=", 1) for item in args.candidates)
        (sample if args.command == "sample" else report)(args.day, candidates)


if __name__ == "__main__":
    main()
