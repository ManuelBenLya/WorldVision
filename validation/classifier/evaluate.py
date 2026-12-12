"""Pre-screen candidates on Claude's labels, draw a blind gold sample, and report.

``prescreen``: story level on the dev (12-03) and test (12-02) labels: how many stories
each candidate colours, the share with the right colour, and how many of the real events
(labelled conflict, protest or cooperation) get their colour; alone and with the actor
gate. For teachers also the 5-class agreement with Claude.

``sample``: the default map of each candidate on the evaluation day (the 750 most
important coloured stories of the pool), then 120 stories drawn uniformly from the union
of those maps (so each map's share of them is a uniform sample of that map) and 80 from
the pool's 1,500 most important stories. Writes the design and, shuffled and without any
prediction, the headlines to label.

``report``: each map's colour precision (Wilson 95% interval) and right points, against
the gold labels of that day, with a paired bootstrap of every candidate against the rule.

A candidate is ``name=rule`` or ``name=<prediction file stem>[@min_score]``, e.g.
``lr=student-nova-pro-lr.pool-2026-12-10@0.5``.

    python -m validation.classifier.evaluate prescreen
    python -m validation.classifier.evaluate sample --day 2026-12-10 --candidates rule=rule ...
    python -m validation.classifier.evaluate report --day 2026-12-10 --candidates rule=rule ...
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys

import duckdb

from validation.classifier.common import ACTOR_GATE, CLASSES, GOLD, PRED, work_file

TOP_N = 750
UNION_SAMPLE, RANDOM_SAMPLE, RANDOM_TOP = 120, 80, 1500
EVENTS = "('conflict', 'protest', 'cooperation')"


def wilson(right: int, n: int) -> str:
    if n == 0:
        return "n/a"
    p, z = right / n, 1.96
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"{p:.0%} ({right}/{n}, {centre - half:.0%}-{centre + half:.0%})"


def colour_sql(spec: str, gate: bool) -> str:
    """A scalar subquery: the candidate's colour of story `s`, or 'grey'."""
    if spec == "rule":
        return "s.rule_colour"
    stem, _, minimum = spec.partition("@")
    gated = f"and {ACTOR_GATE.format(p='p', s='s')}" if gate else ""
    return f"""coalesce((
        select p.cls from '{PRED / (stem + ".parquet")}' as p
        where p.story_id = s.story_id and p.cls in {EVENTS}
            and p.score >= {minimum or 0} {gated}
    ), 'grey')"""


def prescreen() -> None:
    con = duckdb.connect()
    labelled = work_file("labelled.parquet")
    specs = ["rule"]
    for path in sorted(PRED.glob("*.labelled.parquet")):
        stem = path.name.removesuffix(".parquet")
        specs += [stem] if stem.startswith("teacher-") else [stem, f"{stem}@0.5", f"{stem}@0.7"]
    print(
        f"{'candidate':<46} {'gate':<6} per split: coloured, right colour, "
        "real events with their colour"
    )
    for spec in specs:
        for gate in (False, True) if spec != "rule" else (False,):
            rows = con.sql(f"""
                select split,
                    count(*) filter (where c <> 'grey'),
                    count(*) filter (where c <> 'grey' and c = label),
                    count(*) filter (where label in {EVENTS}),
                    count(*) filter (where label in {EVENTS} and c = label)
                from (select s.split, s.label, {colour_sql(spec, gate)} as c from '{labelled}' as s)
                group by 1 order by 1""").fetchall()
            cells = "   ".join(
                f"{split} {col:>3} col, {r / col if col else 0:>4.0%} right, real {rr:>2}/{re}"
                for split, col, r, re, rr in rows
            )
            print(f"{spec:<46} {'actors' if gate else '':<6} {cells}")
        if spec.startswith("teacher-"):
            agree = con.sql(f"""
                select s.split, avg(cast(p.cls = s.label as double)),
                    avg(cast(p.score > 0 as double))
                from '{labelled}' as s join '{PRED / (spec + ".parquet")}' as p using (story_id)
                group by 1 order by 1""").fetchall()
            print(
                " " * 47
                + "5-class agreement with Claude: "
                + "   ".join(f"{split} {a:.0%} (parsed {parsed:.0%})" for split, a, parsed in agree)
            )


def parse_candidates(items: list[str]) -> dict[str, str]:
    out = dict(item.split("=", 1) for item in items)
    if "rule" not in out:
        sys.exit("the candidates must include rule=rule (the baseline)")
    return out


def maps(con: duckdb.DuckDBPyConnection, day: str, candidates: dict[str, str]) -> None:
    """Table `colours` (one column per candidate) and views `map_<name>`."""
    cols = ", ".join(
        f"{colour_sql(spec, gate=True)} as {name}" for name, spec in candidates.items()
    )
    con.sql(f"""create or replace temp table colours as
        select s.story_id, s.importance, s.title, s.source_name, {cols}
        from '{work_file(f"pool-{day}.parquet")}' as s""")
    for name in candidates:
        con.sql(f"""create or replace temp view map_{name} as
            select story_id, {name} as colour from colours where {name} <> 'grey'
            order by importance desc, story_id limit {TOP_N}""")


def sample(day: str, candidates: dict[str, str]) -> None:
    con = duckdb.connect()
    maps(con, day, candidates)
    rng = random.Random(day)
    union = sorted(
        {s for n in candidates for (s,) in con.sql(f"select story_id from map_{n}").fetchall()}
    )
    top = [
        s
        for (s,) in con.sql(
            f"select story_id from colours order by importance desc, story_id limit {RANDOM_TOP}"
        ).fetchall()
    ]
    in_union, in_random = set(rng.sample(union, UNION_SAMPLE)), set(rng.sample(top, RANDOM_SAMPLE))
    for name in candidates:
        size, hits = con.execute(
            f"select count(*), count(*) filter (where story_id in "
            f"(select unnest(?::varchar[]))) from map_{name}",
            [sorted(in_union)],
        ).fetchall()[0]
        print(f"{name:<14} map {size:>4} points, {hits:>3} in the union sample")
    print(f"union of the maps {len(union)}; sample {len(in_union | in_random)} stories")
    design = [(s, s in in_union, s in in_random) for s in sorted(in_union | in_random)]
    con.execute("create temp table design (story_id varchar, in_union boolean, in_random boolean)")
    con.executemany("insert into design values (?, ?, ?)", design)
    con.sql(f"copy design to '{work_file(f'gold-{day}-design.parquet')}'")
    rows = con.sql("""select story_id, source_name, title from colours
        where story_id in (select story_id from design)""").fetchall()
    rng.shuffle(rows)
    blind = [{"story_id": s, "source": o, "title": t} for s, o, t in rows]
    work_file(f"gold-{day}-blind.json").write_text(json.dumps(blind, indent=0, ensure_ascii=False))
    print("headlines to label:", work_file(f"gold-{day}-blind.json"))


def report(day: str, candidates: dict[str, str], draws: int = 10_000) -> None:
    con = duckdb.connect()
    maps(con, day, candidates)
    con.sql(f"""create temp view gold as
        select d.story_id, d.in_union, d.in_random, l.label
        from '{work_file(f"gold-{day}-design.parquet")}' as d
        join read_csv('{GOLD}') as l using (story_id)
        where l.day = date '{day}' and l.label <> 'unknown'""")
    union = con.sql(
        "select count(distinct story_id) from ("
        + " union all ".join(f"select story_id from map_{n}" for n in candidates)
        + ")"
    ).fetchall()[0][0]
    judged = con.sql("select story_id, label from gold where in_union").fetchall()
    label = dict(judged)
    colour = {
        n: dict(con.sql(f"select story_id, colour from map_{n}").fetchall()) for n in candidates
    }
    size = {n: len(c) for n, c in colour.items()}
    print(f"{day}: {len(judged)} union-sample labels (union of the maps: {union} stories)\n")

    def stats(ids: list[str], name: str) -> tuple[int, int]:
        on_map = [s for s in ids if s in colour[name]]
        return len(on_map), sum(colour[name][s] == label[s] for s in on_map)

    ids = [s for s, _ in judged]
    print("Default map (top 750 coloured stories of the day's 24 hours):")
    for name in candidates:
        n, right = stats(ids, name)
        coloured = {s: colour[name][s] for s in ids if s in colour[name]}
        per = "  ".join(
            f"{c} "
            + wilson(
                sum(col == c == label[s] for s, col in coloured.items()),
                sum(col == c for col in coloured.values()),
            )
            for c in ("conflict", "protest", "cooperation")
        )
        print(
            f"  {name:<14} {size[name]:>4} points, right {wilson(right, n):<20} "
            f"~{size[name] * right / n if n else 0:.0f} right points "
            f"(counted: ~{right * union / len(ids):.0f})\n      {per}"
        )

    rng = random.Random(20261212)
    print(
        "\nPaired bootstrap against the rule (95% interval, share of draws where it is not better):"
    )
    for name in candidates:
        if name == "rule":
            continue
        dp, dr = [], []
        for _ in range(draws):
            draw = [rng.choice(ids) for _ in ids]
            (nr, rr), (nc, rc) = stats(draw, "rule"), stats(draw, name)
            if nr and nc:
                dp.append(rc / nc - rr / nr)
                dr.append(size[name] * rc / nc - size["rule"] * rr / nr)
        dp.sort(), dr.sort()
        lo, hi = int(0.025 * len(dp)), int(0.975 * len(dp)) - 1
        print(
            f"  {name:<14} precision {dp[len(dp) // 2]:+.0%} ({dp[lo]:+.0%} to {dp[hi]:+.0%}, "
            f"{sum(d <= 0 for d in dp) / len(dp):.1%})   right points {dr[len(dr) // 2]:+.0f} "
            f"({dr[lo]:+.0f} to {dr[hi]:+.0f}, {sum(d <= 0 for d in dr) / len(dr):.1%})"
        )

    print(f"\nStory level, random sample of the pool's {RANDOM_TOP:,} most important stories:")
    for name in candidates:
        rows = con.sql(
            f"select g.label, c.{name} from gold as g join colours as c using (story_id) "
            "where g.in_random"
        ).fetchall()
        coloured = [(lab, col) for lab, col in rows if col != "grey"]
        real = [(lab, col) for lab, col in rows if lab in ("conflict", "protest", "cooperation")]
        print(
            f"  {name:<14} coloured {len(coloured)}/{len(rows)}, right "
            f"{wilson(sum(lab == col for lab, col in coloured), len(coloured)):<20} "
            f"real events with their colour {sum(lab == col for lab, col in real)}/{len(real)}"
        )
    print(
        "\nGold labels:",
        ", ".join(
            f"{c} {sum(1 for (lab,) in con.sql('select label from gold').fetchall() if lab == c)}"
            for c in CLASSES
        ),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("prescreen")
    for name in ("sample", "report"):
        p = sub.add_parser(name)
        p.add_argument("--day", required=True)
        p.add_argument("--candidates", nargs="+", required=True)
    args = parser.parse_args()
    if args.command == "prescreen":
        prescreen()
    elif args.command == "sample":
        sample(args.day, parse_candidates(args.candidates))
    else:
        report(args.day, parse_candidates(args.candidates))


if __name__ == "__main__":
    main()
