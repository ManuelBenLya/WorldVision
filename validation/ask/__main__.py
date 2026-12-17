"""The news chat's model test (``PROTOCOL.md``).

1. ``snapshot`` freezes the map's 7-day window as the chat would see it: one row per map
   point with its headlines, place, type, importance and the Titan vector of its
   representative headline (Athena ``UNLOAD`` to the lake, then downloaded to the work
   directory). Every candidate answers from the same snapshot. It needs AWS and the
   variables ``make parity`` sets (WORLDVISION_LAKE_URI, WORLDVISION_ATHENA_WORKGROUP).
2. ``run --set dev|test --models a,b`` answers the questions of ``questions.csv`` with
   each model. The first turn of a question is routed and searched once, and every model
   answers from those stories; a follow-up is routed after each model's own answer.
   Results go to ``<snapshot>/runs/<set>/<model>.json``.
3. ``show --set dev --model a`` prints the answers with the headlines they cite.

Run it as ``python -m validation.ask``.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

WORK = Path.home() / ".cache" / "worldvision-ask"
HERE = Path(__file__).parent

SNAPSHOT_SQL = """
with vectors as (
    select story_key, arbitrary(embedding) as embedding
    from bronze.story_groups
    where slot_date >= current_date - interval '10' day
      and embedding is not null
    group by story_key
),
others as (
    select
        story_id,
        slice(array_agg(title order by n_outlets desc, first_seen, story_key), 1, 3)
            as other_titles
    from marts.mart_map_story_headlines
    group by story_id
)
select
    s.story_id,
    s.title,
    o.other_titles,
    s.source_name,
    s.source_url,
    s.n_stories,
    s.n_outlets,
    s.importance,
    s.news_type,
    s.news_type_name,
    s.geo_source,
    s.country_iso3,
    s.country_name,
    c.continent_name,
    s.location_name,
    s.lat,
    s.lon,
    cast(s.first_seen as timestamp(3)) as first_seen,
    cast(s.last_seen as timestamp(3)) as last_seen,
    v.embedding
from marts.mart_map_stories as s
left join others as o
    on s.story_id = o.story_id
left join vectors as v
    on s.lead_story_key = v.story_key
left join marts.dim_country as c
    on s.country_iso3 = c.country_iso3
where s.has_title
  and s.news_type <> 'no_headline'
"""


def snapshot() -> Path:
    import boto3
    import pyarrow as pa
    import pyarrow.parquet as pq

    from serving.athena import Athena

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    bucket = os.environ["WORLDVISION_LAKE_URI"].removeprefix("s3://").rstrip("/")
    prefix = f"ask/snapshots/{stamp}/"
    athena = Athena(os.environ["WORLDVISION_ATHENA_WORKGROUP"], boto3.client("athena"))
    athena.run(
        f"unload ({SNAPSHOT_SQL}) to 's3://{bucket}/{prefix}' "
        "with (format = 'PARQUET', compression = 'ZSTD')"
    )
    s3 = boto3.client("s3")
    keys = [
        o["Key"]
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix)
        for o in page.get("Contents", [])
    ]
    folder = WORK / stamp
    folder.mkdir(parents=True, exist_ok=True)
    parts = []
    for n, key in enumerate(keys):
        local = folder / f"part-{n}.parquet"
        s3.download_file(bucket, key, str(local))
        parts.append(pq.read_table(local))
        local.unlink()
    table = pa.concat_tables(parts)
    path = folder / "index.parquet"
    pq.write_table(table, path, compression="zstd")
    s3.delete_objects(Bucket=bucket, Delete={"Objects": [{"Key": k} for k in keys]})
    print(f"{table.num_rows} stories → {path}")
    return path


def latest_snapshot() -> Path:
    return max(p for p in WORK.iterdir() if (p / "index.parquet").exists())


def questions(set_name: str, only: list[str] | None = None) -> list[dict[str, str]]:
    with (HERE / "questions.csv").open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["set"] == set_name]
    return [r for r in rows if not only or r["id"] in only]


def story_json(story) -> dict[str, Any]:
    out = asdict(story)
    out["first_seen"] = story.first_seen.isoformat()
    out["last_seen"] = story.last_seen.isoformat()
    return out


def result_json(result) -> dict[str, Any]:
    route = result.route
    return {
        "question": result.question,
        "route": {
            "language": route.language,
            "kind": route.kind,
            "query": asdict(route.query),
            "refs": list(route.refs),
        },
        "stories": [story_json(s) for s in result.stories],
        "answer": {
            "intro": result.answer.intro,
            "points": [{"text": p.text, "story": p.story} for p in result.answer.points],
            "note": result.answer.note,
        },
        "raw": result.raw,
        "usd": round(result.usd, 6),
        "seconds": round(result.seconds, 2),
        "retries": result.retries,
    }


def run(set_name: str, models: list[str], snapshot_dir: Path, only: list[str] | None) -> None:
    from ask import router
    from ask.bedrock import MODELS, Bedrock
    from ask.chat import ask, find_stories
    from ask.index import StoryIndex

    index = StoryIndex.from_parquet(str(snapshot_dir / "index.parquet"))
    bedrock = Bedrock(max_usd=5.0)
    results: dict[str, list[dict[str, Any]]] = {m: [] for m in models}
    for q in questions(set_name, only):
        turns = [t.strip() for t in q["turns"].split("||")]
        first_route = router.route(bedrock, index, [], turns[0])
        first_stories = find_stories(bedrock, index, first_route, [])

        def one(model_name: str, q=q, turns=turns, route=first_route, stories=first_stories):
            model = MODELS[model_name]
            record: dict[str, Any] = {
                "id": q["id"],
                "kind": q["kind"],
                "lang": q["lang"],
                "expected": q["expected"],
                "turns": [],
            }
            history = []
            for n, text in enumerate(turns):
                try:
                    result = ask(
                        bedrock,
                        model,
                        index,
                        history,
                        text,
                        route=route if n == 0 else None,
                        stories=stories if n == 0 else None,
                    )
                except Exception as exc:  # a refused answer, throttling, a timeout
                    error = f"{type(exc).__name__}: {exc}"
                    record["turns"].append({"question": text, "error": error})
                    break
                record["turns"].append(result_json(result))
                history.append(result)
            return model_name, record

        with ThreadPoolExecutor(len(models)) as pool:
            for model_name, record in pool.map(one, models):
                results[model_name].append(record)
        print(f"{q['id']} done · ${bedrock.usd:.4f} so far", flush=True)
    out = snapshot_dir / "runs" / set_name
    out.mkdir(parents=True, exist_ok=True)
    for model_name, records in results.items():
        path = out / f"{model_name}.json"
        if only and path.exists():  # a partial run updates the questions it ran
            kept = [r for r in json.loads(path.read_text()) if r["id"] not in only]
            records = sorted(kept + records, key=lambda r: r["id"])
        path.write_text(json.dumps(records, indent=1, ensure_ascii=False))
        usd = sum(t.get("usd", 0) for r in records for t in r["turns"])
        errors = sum("error" in t for r in records for t in r["turns"])
        print(f"{model_name}: {len(records)} questions, {errors} errors, ${usd:.4f} → {path}")


def show(set_name: str, model: str, snapshot_dir: Path, only: list[str] | None) -> None:
    records = json.loads((snapshot_dir / "runs" / set_name / f"{model}.json").read_text())
    for r in records:
        if only and r["id"] not in only:
            continue
        for t in r["turns"]:
            print(f"\n=== {r['id']} · {t['question']}")
            if "error" in t:
                print(f"  ERROR {t['error']}")
                continue
            route = t["route"]
            print(f"  route: {route['language']} · {route['kind']} · {route['query']}")
            print(
                f"  refs {route['refs']} · {len(t['stories'])} stories · ${t['usd']:.4f}"
                f" · {t['seconds']}s · retries {t['retries']}"
            )
            a = t["answer"]
            if a["intro"]:
                print(f"  INTRO {a['intro']}")
            for p in a["points"]:
                s = t["stories"][p["story"] - 1]
                print(f"  - {p['text']}  [{p['story']}]")
                print(f"      ← {' / '.join([s['title'], *s['other_titles']])}")
            if a["note"]:
                print(f"  NOTE {a['note']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("snapshot", help="freeze the map window with its vectors")
    run_p = commands.add_parser("run", help="answer a set of questions with each model")
    show_p = commands.add_parser("show", help="print a model's answers")
    for p in (run_p, show_p):
        p.add_argument("--set", default="dev", choices=("dev", "test"))
        p.add_argument("--snapshot", type=Path, default=None)
        p.add_argument("--only", nargs="*", help="question ids")
    run_p.add_argument("--models", required=True, help="comma-separated keys of ask.bedrock.MODELS")
    show_p.add_argument("--model", required=True)
    args = parser.parse_args(argv)
    if args.command == "snapshot":
        snapshot()
    elif args.command == "run":
        run(args.set, args.models.split(","), args.snapshot or latest_snapshot(), args.only)
    else:
        show(args.set, args.model, args.snapshot or latest_snapshot(), args.only)
    return 0


if __name__ == "__main__":
    sys.exit(main())
