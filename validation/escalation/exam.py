"""Does a high escalation score mean an unusual week? (``PROTOCOL.md``)

1. ``draw`` picks the high and normal cases from the served scores and writes
   ``key.csv``, which the reader does not open, and ``dev_key.csv``.
2. ``cases`` reads their headlines from the lake and writes ``cases.md`` (test) and
   ``dev.md`` (format check), shuffled, with opaque ids and no scores.
3. ``second`` labels the same cases with gpt-oss-120b.
4. ``score`` compares ``labels.csv`` with the key and prints the result.

Run it as ``python -m validation.escalation.exam``. The first two need AWS and the variables
``make parity`` sets (WORLDVISION_LAKE_URI, WORLDVISION_ATHENA_WORKGROUP).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import re
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from typing import Any

HERE = Path(__file__).parent
WORK = Path.home() / ".cache" / "worldvision-escalation"
SERVING = "https://d32z3g75q7i860.cloudfront.net/serving/"

SEED = 20261228
WEEKS = tuple(date(2026, 12, d) for d in (1, 8, 15, 22))
TOP = 15
MIN_VIOLENCE_ARTICLES = 50
MIN_RISK = 0.1
N_DEV = 6
SEEN_WEEK = date(2026, 12, 22)
SEEN = set(
    [
        "BHS",
        "ROU",
        "NOR",
        "ARG",
        "SGP",
        "FIN",
        "CHN",
        "PHL",
        "BLZ",
        "DEU",
        "DNK",
        "UKR",
        "MOZ",
        "HKG",
        "BRB",
        "ISL",
    ]
)
CONFLICT_ROOTS = ("15", "16", "17", "18", "19", "20")
LISTS = (
    ("Most covered", "any", 8),
    ("Conflict or coercion", "conflict", 5),
    ("Protest", "protest", 5),
)
SAME_HEADLINE = 0.5  # share of words in common

MIN_HIGH = 0.80
MIN_GAP = 0.30
MIN_GAP_LOW = 0.10
RESAMPLES = 10_000
MAX_USD = 0.25
KINDS = {"conflict": "conflict", "protest": "protest", "sentiment": "crisis"}


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _served(table: str) -> list[dict[str, Any]]:
    import pyarrow.parquet as pq

    def fetch(path: str, to: Path) -> Path:
        subprocess.run(["curl", "-sf", "--max-time", "60", "-o", to, SERVING + path], check=True)
        return to

    manifest = json.loads(fetch("_manifest.json", WORK / "manifest.json").read_text())
    files = manifest["tables"][table]["files"]
    rows: list[dict[str, Any]] = []
    for n, file in enumerate(files):
        rows += pq.read_table(fetch(file["path"], WORK / f"{table}-{n}.parquet")).to_pylist()
    return rows


def _athena():
    import boto3

    from serving.athena import Athena

    return Athena(os.environ["WORLDVISION_ATHENA_WORKGROUP"], boto3.client("athena"))


def _in_weeks(column: str) -> str:
    return " or ".join(
        f"{column} between date '{w - timedelta(days=6)}' and date '{w}'" for w in WEEKS
    )


def _week_of(column: str) -> str:
    whens = " ".join(f"when {column} <= date '{w}' then date '{w}'" for w in WEEKS)
    return f"case {whens} end"


def draw() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    articles = {
        (iso3, date.fromisoformat(week)): int(n)
        for iso3, week, n in _athena().rows(
            f"""
            select action_country_iso3, {_week_of("date_added_day")}, count(distinct source_url)
            from intermediate.int_events__categorized
            where category_key = 'armed_violence' and not is_backdated
              and action_country_iso3 is not null and ({_in_weeks("date_added_day")})
            group by 1, 2
            """
        )
    }
    risk = {
        r["country_iso3"]: r["violence_risk"]
        for r in _served("country_violence_risk")
        if str(r["month_start"])[:10] == "2026-12-01"
    }
    names = {r["country_iso3"]: r["country_name"] for r in _served("countries")}
    scores = defaultdict(list)
    for r in _served("country_instability"):
        week = date.fromisoformat(str(r["date_day"])[:10])
        iso3 = r["country_iso3"]
        if week not in WEEKS or r["escalation_score"] is None:
            continue
        if (
            articles.get((iso3, week), 0) >= MIN_VIOLENCE_ARTICLES
            or (risk.get(iso3) or 0) >= MIN_RISK
        ):
            scores[week].append(r)
    rng = random.Random(SEED)
    test, between = [], []
    for week in WEEKS:
        rows = sorted(scores[week], key=lambda r: (-r["escalation_score"], r["country_iso3"]))
        middle = median(r["escalation_score"] for r in rows)
        keep = [r for r in rows if not (week == SEEN_WEEK and r["country_iso3"] in SEEN)]
        top = {r["country_iso3"] for r in rows[:TOP]}
        high = [r for r in keep if r["country_iso3"] in top]
        low = [r for r in keep if r["escalation_score"] < middle and r["country_iso3"] not in top]
        normal = rng.sample(low, min(len(high), len(low)))
        test += [(r, week, "high") for r in high] + [(r, week, "normal") for r in normal]
        between += [
            (r, week, "between")
            for r in keep
            if r["country_iso3"] not in top and r["escalation_score"] >= middle
        ]
        print(f"{week}: {len(rows)} eligible, {len(high)} high, {len(normal)} normal")
    for name, picked in (("key", test), ("dev_key", rng.sample(between, N_DEV))):
        rng.shuffle(picked)
        _write(
            WORK / f"{name}.csv",
            [
                {
                    "case_id": hashlib.sha256(
                        f"{SEED}|{r['country_iso3']}|{week}".encode()
                    ).hexdigest()[:8],
                    "country_iso3": r["country_iso3"],
                    "country": names[r["country_iso3"]],
                    "week": week,
                    "group": group,
                    "escalation_score": r["escalation_score"],
                    "top_driver": r["top_driver"],
                }
                for r, week, group in picked
            ],
        )


def _words(title: str) -> set[str]:
    return set(re.findall(r"\w+", title.lower()))


def _distinct(titles: list[tuple[str, int]], limit: int) -> list[tuple[str, int]]:
    """The most covered titles, leaving out those that nearly repeat one already kept."""
    kept: list[tuple[str, int]] = []
    for title, outlets in titles:
        words = _words(title)
        if len(words) < 3:
            continue
        if all(len(words & _words(k)) / len(words | _words(k)) < SAME_HEADLINE for k, _ in kept):
            kept.append((title, outlets))
        if len(kept) == limit:
            break
    return kept


def cases() -> None:
    picked = {name: _read(WORK / f"{name}.csv") for name in ("key", "dev_key")}
    wanted = {(r["country_iso3"], r["week"]) for rows in picked.values() for r in rows}
    countries = ", ".join(sorted({f"'{iso3}'" for iso3, _ in wanted}))
    conflict = ", ".join(f"'{root}'" for root in CONFLICT_ROOTS)
    rows = _athena().rows(
        f"""
        with titles as (
            select document_url, max(page_title) as title
            from staging.stg_gdelt__gkg
            where slot_date between date '2026-11-25' and date '2026-12-23'
              and page_title is not null
            group by document_url
        ),
        articles as (
            select
                e.action_country_iso3 as iso3, {_week_of("e.date_added_day")} as week,
                t.title, e.source_domain,
                e.event_root_code in ({conflict}) as is_conflict,
                e.event_root_code = '14' as is_protest
            from marts.fct_events as e
            join titles as t on t.document_url = e.source_url
            where not e.is_backdated and e.action_country_iso3 in ({countries})
              and ({_in_weeks("e.date_added_day")})
        ),
        grouped as (
            select
                iso3, week, regexp_replace(lower(title), '[^\\p{{L}}\\p{{N}}]+', ' ') as title_key,
                min(title) as title, count(distinct source_domain) as outlets,
                bool_or(is_conflict) as is_conflict, bool_or(is_protest) as is_protest
            from articles group by 1, 2, 3
        ),
        ranked as (
            select
                *,
                row_number() over (partition by iso3, week order by outlets desc, title) as n_any,
                row_number() over (
                    partition by iso3, week, is_conflict order by outlets desc, title
                ) as n_conflict,
                row_number() over (
                    partition by iso3, week, is_protest order by outlets desc, title
                ) as n_protest
            from grouped
        )
        select iso3, cast(week as varchar), title, outlets, is_conflict, is_protest,
            n_any <= 40, n_conflict <= 30, n_protest <= 30
        from ranked
        where n_any <= 40 or (is_conflict and n_conflict <= 30) or (is_protest and n_protest <= 30)
        order by outlets desc, title
        """
    )
    titles: dict[tuple[str, str, str], list[tuple[str, int]]] = defaultdict(list)
    for iso3, week, title, outlets, is_conflict, is_protest, *_ in rows:
        for kind, fits in (("any", "true"), ("conflict", is_conflict), ("protest", is_protest)):
            if fits == "true":
                titles[iso3, week, kind].append((title, int(outlets)))
    for name, out in (("key", "cases"), ("dev_key", "dev")):
        texts = {}
        for r in picked[name]:
            week = date.fromisoformat(r["week"])
            lines = [f"{r['country']}, {week - timedelta(days=6):%-d %b} to {week:%-d %b %Y}"]
            for heading, kind, limit in LISTS:
                found = _distinct(titles[r["country_iso3"], r["week"], kind], limit)
                lines.append(f"{heading}:")
                lines += [f"- {outlets} · {title[:160]}" for title, outlets in found] or [
                    "- (none)"
                ]
            texts[r["case_id"]] = "\n".join(lines)
        (WORK / f"{out}.json").write_text(json.dumps(texts, indent=1, ensure_ascii=False))
        (WORK / f"{out}.md").write_text(
            "\n\n".join(f"## {i}\n{text}" for i, text in texts.items()) + "\n"
        )
        print(f"{len(texts)} cases → {WORK / out}.md")


def second(name: str) -> None:
    from ask.bedrock import ROUTER, Bedrock

    rubric = (HERE / "RUBRIC.md").read_text()
    texts = json.loads((WORK / f"{name}.json").read_text())
    bedrock = Bedrock(max_usd=MAX_USD)

    def one(item: tuple[str, str]) -> dict[str, str]:
        case_id, text = item
        for _ in range(2):
            message = [{"role": "user", "content": [{"text": text}]}]
            reply = bedrock.converse(ROUTER, rubric, message, 2000).text
            try:
                got = json.loads(reply[reply.index("{") : reply.rindex("}") + 1])
                return {
                    "case_id": case_id,
                    **{k: got.get(k) or "" for k in ("unusual", "kind", "event")},
                }
            except ValueError:
                continue
        return {"case_id": case_id, "unusual": "unclear", "kind": "", "event": "no valid answer"}

    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(one, texts.items()))
    _write(WORK / f"{name}-second.csv", rows)
    print(f"{len(rows)} cases, ${bedrock.usd:.4f}")


def _result(key: list[dict[str, str]], labels: dict[str, dict[str, str]]) -> dict[str, float]:
    def shares(rows: list[dict[str, str]]) -> dict[str, float]:
        out = {}
        for group in ("high", "normal"):
            yes = [labels[r["case_id"]]["unusual"] == "yes" for r in rows if r["group"] == group]
            out[group] = sum(yes) / len(yes) if yes else float("nan")
        return out

    by_country = defaultdict(list)
    for r in key:
        by_country[r["country_iso3"]].append(r)
    countries = sorted(by_country)
    rng = random.Random(SEED)
    gaps = []
    for _ in range(RESAMPLES):
        rows = [r for c in rng.choices(countries, k=len(countries)) for r in by_country[c]]
        s = shares(rows)
        if s["high"] == s["high"] and s["normal"] == s["normal"]:
            gaps.append(s["high"] - s["normal"])
    gaps.sort()
    whole = shares(key)
    return {
        **whole,
        "gap": whole["high"] - whole["normal"],
        "low": gaps[int(0.025 * len(gaps))],
        "top": gaps[int(0.975 * len(gaps)) - 1],
    }


def score() -> None:
    key = _read(WORK / "key.csv")
    readers = {"first reader": HERE / "labels.csv", "second reader": WORK / "cases-second.csv"}
    labels = {name: {r["case_id"]: r for r in _read(path)} for name, path in readers.items()}
    for name, got in labels.items():
        if set(got) != {r["case_id"] for r in key}:
            raise SystemExit(f"{name}: the labels do not cover the cases")
        r = _result(key, got)
        first = r["high"] >= MIN_HIGH
        then = r["gap"] >= MIN_GAP and r["low"] > MIN_GAP_LOW
        print(
            f"{name}: high {r['high']:.0%}, normal {r['normal']:.0%}, gap {r['gap'] * 100:+.0f} "
            f"points (95% {r['low'] * 100:+.0f} to {r['top'] * 100:+.0f}) · "
            f"criterion 1 {'yes' if first else 'no'}, criterion 2 {'yes' if then else 'no'} · "
            f"{'PASS' if first and then else 'FAIL'}"
        )
        for week in WEEKS:
            rows = [k for k in key if k["week"] == str(week)]
            for group in ("high", "normal"):
                ids = [k["case_id"] for k in rows if k["group"] == group]
                yes = sum(got[i]["unusual"] == "yes" for i in ids)
                print(f"  {week} {group:6} {yes}/{len(ids)}")
        named = [k for k in key if k["group"] == "high" and got[k["case_id"]]["unusual"] == "yes"]
        same = sum(KINDS.get(k["top_driver"]) == got[k["case_id"]]["kind"] for k in named)
        print(f"  driver matches the kind of event: {same}/{len(named)}")
    a, b = labels.values()
    agree = sum((a[i]["unusual"] == "yes") == (b[i]["unusual"] == "yes") for i in a)
    print(f"both readers agree: {agree}/{len(a)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("draw", "cases", "score"):
        commands.add_parser(name)
    commands.add_parser("second").add_argument("--set", default="cases", choices=("cases", "dev"))
    args = parser.parse_args()
    if args.command == "second":
        second(args.set)
    else:
        {"draw": draw, "cases": cases, "score": score}[args.command]()


if __name__ == "__main__":
    main()
