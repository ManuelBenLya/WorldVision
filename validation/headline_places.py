"""Does placing a story at the city its headline names put it in the right place?

The map's point used to come from GDELT's events and the LLM's country (ADR-0011). The LLM
now also reads the city and the region the headline names, and dbt looks them up in
GeoNames and Natural Earth (``int_map__headline_places``). This script measures both points
against places labelled blind, on one day of the cloud map (the 24 hours ending at the
day's last story):

    python -m validation.headline_places export --day 2026-12-17   # Athena, AWS_PROFILE
    python -m validation.headline_places sample --day 2026-12-17
    # label the blind file into validation/headline_places_gold.csv
    python -m validation.headline_places label --day 2026-12-17    # Bedrock, AWS_PROFILE
    python -m validation.headline_places place --day 2026-12-17    # dbt on DuckDB
    python -m validation.headline_places report --day 2026-12-17

- ``export``: the day's titled stories with the point the map gives them today.
- ``sample``: 250 of them drawn uniformly, written shuffled with their source and headline
  only.
- ``label``: the pipeline's prompt and model (``enrichment.headlines``) on the sample.
- ``place``: the pipeline's own SQL on those answers: dbt builds
  ``int_map__headline_places`` on DuckDB, from a GeoNames download and the seeds.
- ``report``: how often each point falls within the gold place's radius, on the stories
  whose headline names a place below the country; and what the new point does to the
  stories whose headline names none.

Gold labels (``validation/headline_places_gold.csv``): for each headline, the country where
the story happens (ISO-3, ``none`` or ``global``), the most precise place below the country
that the headline names or points to (``kind`` city or region, else ``none``), that
place's coordinates and a radius in km within which a point is right (30 for a city; the
region's size for a region). The labeller reads only the source and the headline.

The new point is the headline's place when dbt finds it, else today's point: the stories
are not labelled again for the rest of the label, so a change of country is not measured
here (``validation/classifier/news_types.py`` measures the country).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from enrichment.headlines import MODELS, HeadlineClassifier, Reading, write_labels
from validation.classifier.common import PRED, REPO, work_file
from validation.classifier.teacher import Ledger

GOLD = REPO / "validation" / "headline_places_gold.csv"
SAMPLE = 250
MODEL = "gpt-oss-120b-flex"
DBT = Path(sys.executable).with_name("dbt")


def pool_file(day: str) -> Path:
    return work_file(f"places-pool-{day}.parquet")


def export(day: str) -> None:
    import boto3

    from serving.athena import Athena

    athena = Athena("worldvision", boto3.client("athena", region_name="eu-west-1"))
    end = athena.scalar(
        "select max(last_seen) from marts.mart_map_stories "
        f"where cast(last_seen as date) = date '{day}'"
    )
    rows = athena.rows(f"""
        select story_id, title, source_name, news_type, geo_source, geo_precision,
            location_name, country_iso3, cast(lat as varchar), cast(lon as varchar)
        from marts.mart_map_stories
        where has_title and news_type <> 'no_headline'
            and last_seen > timestamp '{end}' - interval '1' day
            and last_seen <= timestamp '{end}'""")
    names = ["story_id", "title", "source_name", "news_type", "geo_source", "geo_precision"]
    names += ["location_name", "country_iso3"]
    columns = {name: [r[i] for r in rows] for i, name in enumerate(names)}
    columns["lat"] = [float(r[8]) if r[8] else None for r in rows]
    columns["lon"] = [float(r[9]) if r[9] else None for r in rows]
    pq.write_table(pa.table(columns), pool_file(day))
    print(f"{day}: window ends {end}, {len(rows)} titled stories -> {pool_file(day)}")


def sample(day: str) -> None:
    pool = pq.read_table(pool_file(day)).to_pylist()
    rng = random.Random(f"places-{day}")
    drawn = rng.sample(pool, SAMPLE)
    pq.write_table(
        pa.table({"story_id": sorted(r["story_id"] for r in drawn)}),
        work_file(f"places-design-{day}.parquet"),
    )
    rng.shuffle(drawn)
    blind = [
        {"story_id": r["story_id"], "source": r["source_name"], "title": r["title"]} for r in drawn
    ]
    path = work_file(f"places-blind-{day}.json")
    path.write_text(json.dumps(blind, indent=0, ensure_ascii=False))
    print(f"{len(blind)} stories to label -> {path}")


def _design(day: str) -> list[dict]:
    ids = set(pq.read_table(work_file(f"places-design-{day}.parquet"))["story_id"].to_pylist())
    return [r for r in pq.read_table(pool_file(day)).to_pylist() if r["story_id"] in ids]


def label(day: str, cap: float) -> None:
    rows = [(r["story_id"], r["title"]) for r in _design(day)]
    ledger = Ledger(cap)
    ledger.check(0.01)  # stop before writing an empty answer file
    classifier = HeadlineClassifier(MODELS[MODEL], max_usd=cap - ledger.data["usd"], workers=2)
    start = time.perf_counter()
    got = classifier.classify(rows)
    ledger.add(f"places-{MODEL}", classifier.usd)
    PRED.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "story_id": [s for s, _ in rows],
                "title": [t for _, t in rows],
                "news_type": [got[s].news_type if s in got else None for s, _ in rows],
                "country": [got[s].place if s in got else None for s, _ in rows],
                "city": [got[s].city if s in got else None for s, _ in rows],
                "region": [got[s].region if s in got else None for s, _ in rows],
            }
        ),
        PRED / f"places-{MODEL}.{day}.parquet",
    )
    print(
        f"{MODEL}: {len(got)}/{len(rows)} answered in {time.perf_counter() - start:.0f} s, "
        f"${classifier.usd:.4f}; total spend ${ledger.data['usd']:.4f}"
    )


def place(day: str) -> None:
    """Build int_map__headline_places on DuckDB from the answers, as the pipeline does."""
    from ingestion import geonames
    from ingestion.lake import open_lake
    from ingestion.settings import Settings

    predictions = pq.read_table(PRED / f"places-{MODEL}.{day}.parquet").to_pylist()
    data_dir = work_file(f"places-dbt-{day}")
    shutil.rmtree(data_dir, ignore_errors=True)
    (data_dir / "warehouse").mkdir(parents=True)
    settings = Settings(data_dir=data_dir, lake_uri=None)

    # One GeoNames download, kept in the work folder for the next runs.
    cache = work_file("geonames-cities.parquet")
    if not cache.exists():
        geonames.fetch_cities(settings)
        shutil.copy(next((data_dir / "lake/bronze").rglob("*.parquet")), cache)
    else:
        target = data_dir / "lake" / geonames.snapshot_key("2026-12")
        target.parent.mkdir(parents=True)
        shutil.copy(cache, target)

    # The story id stands for the story_key: the view keys labels by it.
    rows = [
        (p["story_id"], p["title"], Reading(p["news_type"], p["country"], p["city"], p["region"]))
        for p in predictions
        if p["news_type"]
    ]
    write_labels(open_lake(str(data_dir / "lake")), rows, MODELS[MODEL].model_id, datetime.now(UTC))

    project = work_file("places-transform")
    shutil.rmtree(project, ignore_errors=True)
    shutil.copytree(
        REPO / "transform", project, ignore=shutil.ignore_patterns("target", "logs", ".user.yml")
    )
    env = {**os.environ, "WORLDVISION_DATA_DIR": str(data_dir)}
    command = [
        str(DBT),
        "--no-use-colors",
        "build",
        "-s",
        "+int_map__headline_places",
        "--resource-type",
        "model",
        "--resource-type",
        "seed",
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
    ]
    result = subprocess.run(command, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(result.stdout[-4000:])

    import duckdb

    con = duckdb.connect(str(data_dir / "warehouse" / "worldvision.duckdb"), read_only=True)
    places = con.sql("select * from intermediate.int_map__headline_places").fetch_arrow_table()
    pq.write_table(places, PRED / f"places-found-{day}.parquet")
    print(f"{places.num_rows} of {len(rows)} headlines placed below the country")


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def wilson(right: int, n: int) -> str:
    if n == 0:
        return "n/a"
    p, z = right / n, 1.96
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"{p:.0%} ({right}/{n}, {centre - half:.0%}-{centre + half:.0%})"


def report(day: str, draws: int = 10_000) -> None:
    with GOLD.open(newline="") as f:
        gold = {r["story_id"]: r for r in csv.DictReader(f) if r["day"] == day}
    stories = {r["story_id"]: r for r in _design(day)}
    predictions = {
        r["story_id"]: r for r in pq.read_table(PRED / f"places-{MODEL}.{day}.parquet").to_pylist()
    }
    found = {
        r["story_key"]: r for r in pq.read_table(PRED / f"places-found-{day}.parquet").to_pylist()
    }
    print(f"{day}: {len(gold)} gold labels of {len(stories)} sampled stories\n")

    def within(point, g) -> bool:
        """Within the gold place's radius, or its alternative's (a story that happens in
        two places: a law passed in the capital about a state)."""
        lat, lon = point
        if lat is None:
            return False
        targets = [(g["lat"], g["lon"], g["radius_km"]), (g["lat2"], g["lon2"], g["radius2_km"])]
        return any(t[0] and km(lat, lon, float(t[0]), float(t[1])) <= float(t[2]) for t in targets)

    def points(story_id: str) -> dict[str, tuple]:
        s, h = stories[story_id], found.get(story_id)
        old = (s["lat"], s["lon"], s["geo_precision"])
        new = (h["lat"], h["lon"], h["place_precision"]) if h else old
        # A headline's region gives way to a city-level point the map already had.
        keep_city = h and h["place_precision"] == "region" and s["geo_precision"] == "city"
        return {"today": old, "headline": new, "headline_city_first": old if keep_city else new}

    named = [g for g in gold.values() if g["kind"] in ("city", "region")]
    variants = ("today", "headline", "headline_city_first")
    print("Stories whose headline names a place below the country, point within the radius:")
    hits = {v: [within(points(g["story_id"])[v][:2], g) for g in named] for v in variants}
    for v in variants:
        print(f"  {v:<20} {wilson(sum(hits[v]), len(named))}")
    for kind in ("city", "region"):
        subset = [i for i, g in enumerate(named) if g["kind"] == kind]
        line = "  ".join(
            f"{v} {wilson(sum(hits[v][i] for i in subset), len(subset))}" for v in variants
        )
        print(f"    gold {kind:<6} {line}")

    rng = random.Random(20261218)
    idx = list(range(len(named)))
    for v in variants[1:]:
        diffs = sorted(
            sum(hits[v][i] - hits["today"][i] for i in draw) / len(draw)
            for draw in ([rng.choice(idx) for _ in idx] for _ in range(draws))
        )
        print(
            f"  {v} - today: {diffs[draws // 2]:+.1%} "
            f"({diffs[int(0.025 * draws)]:+.1%} to {diffs[int(0.975 * draws) - 1]:+.1%})"
        )

    print("\nHeadline places dbt found:")
    placed = [s for s in stories if s in found]
    right = [
        s
        for s in placed
        if s in gold
        and gold[s]["kind"] in ("city", "region")
        and within((found[s]["lat"], found[s]["lon"]), gold[s])
    ]
    no_place = [s for s in placed if s in gold and gold[s]["kind"] == "none"]
    print(
        f"  {len(placed)} of {len(stories)} stories; within the gold radius "
        f"{wilson(len(right), len(placed))}; gold says the headline names no place: "
        f"{len(no_place)}"
    )
    missed = [g for g in named if g["story_id"] not in found]
    said = [
        g
        for g in missed
        if (predictions.get(g["story_id"]) or {}).get("city")
        or (predictions.get(g["story_id"]) or {}).get("region")
    ]
    print(
        f"  named places not found: {len(missed)} (the model named one for {len(said)}: "
        "not in the gazetteer or another spelling)"
    )

    print("\nWrong headline points (beyond the radius, or no place in the headline):")
    for s in placed:
        g = gold.get(s)
        if g and not (g["kind"] != "none" and within((found[s]["lat"], found[s]["lon"]), g)):
            p = predictions[s]
            print(
                f"  - {stories[s]['title'][:90]!r}\n    model: {p['country']} | {p['city']} | "
                f"{p['region']} -> {found[s]['place_name']} ({found[s]['place_precision']}); "
                f"gold: {g['country']} {g['place']} ({g['kind']})"
            )

    print("\nNamed places the new point still misses:")
    for g in named:
        if not within(points(g["story_id"])["headline"][:2], g):
            p = predictions.get(g["story_id"], {})
            print(
                f"  - {stories[g['story_id']]['title'][:90]!r}: gold {g['place']} "
                f"({g['kind']}); model {p.get('country')} | {p.get('city')} | {p.get('region')}"
            )

    kinds: dict[str, int] = {}
    for g in gold.values():
        kinds[g["kind"]] = kinds.get(g["kind"], 0) + 1
    print("\nGold kinds:", kinds)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("export", "sample", "label", "place", "report"):
        p = sub.add_parser(name)
        p.add_argument("--day", required=True)
        if name == "label":
            p.add_argument("--cap", type=float, default=3.5, help="total Bedrock spend, dollars")
    args = parser.parse_args()
    if args.command == "label":
        label(args.day, args.cap)
    else:
        {"export": export, "sample": sample, "place": place, "report": report}[args.command](
            args.day
        )


if __name__ == "__main__":
    main()
