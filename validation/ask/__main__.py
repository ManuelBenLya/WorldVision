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
4. ``label --set test`` writes the blind labelling files to ``<snapshot>/label/<set>/``,
   with opaque ids and no model names, shuffled across questions and models:
   - ``points.csv``: one row per point, with the cited story's headlines;
   - ``framing.csv`` and ``stories.md``: the intros and notes, grouped by the stories
     their answer was given (listed once in ``stories.md``), shuffled within a group;
   - ``answers.csv``: one row per question and model, for the declines and the language;
   - ``points_user.csv``: the user's blind sample of 50 points from English and Spanish
     answers, without Claude's labels;
   - ``key.csv``: which model wrote each row. ``score`` reads it; labelling does not.
5. ``score --set test [--user points_user.csv]`` reports each model against the
   pre-registered criterion and picks the cheapest model that passes.

Run it as ``python -m validation.ask``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

WORK = Path.home() / ".cache" / "worldvision-ask"
HERE = Path(__file__).parent

SEED = 20261217
USER_SAMPLE = 50
USER_LANGUAGES = ("en", "es")
LABELS = ("supported", "partial", "unsupported")
MIN_SUPPORTED = 0.95
MIN_DECLINED = 4
MIN_LANGUAGE = 38

POINT_COLUMNS = ["sentence_id", "question", "text", "story", "label", "note"]
USER_COLUMNS = ["sentence_id", "question", "text", "story", "label_user", "note"]
FRAMING_COLUMNS = ["sentence_id", "stories", "question", "part", "text", "label", "note"]
ANSWER_COLUMNS = ["answer_id", "kind", "expected", "lang", "dialogue", "declined", "language_ok"]
KEY_COLUMNS = ["row_id", "file", "model", "question_id", "turn", "part", "point"]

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


def _story_text(story: dict[str, Any]) -> str:
    """A story as the answering model saw it."""
    n = story["n_headlines"]
    told = "1 headline" if n == 1 else f"{n} headlines"
    head = (
        f"{story['first_seen'][:10]} · {story['country_name'] or 'no country'}"
        f" · {story['news_type_name']} · {told}"
    )
    return head + ": " + " / ".join([story["title"], *story["other_titles"]])


def _opaque(*parts: object) -> str:
    return hashlib.sha256("|".join(map(str, (SEED, *parts))).encode()).hexdigest()[:10]


def _write(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def label(set_name: str, snapshot_dir: Path) -> Path:
    runs = snapshot_dir / "runs" / set_name
    records = {p.stem: json.loads(p.read_text()) for p in sorted(runs.glob("*.json"))}
    points: list[dict[str, Any]] = []
    framing: dict[str, list[dict[str, Any]]] = defaultdict(list)
    story_sets: dict[str, list[dict[str, Any]]] = {}
    answers: list[dict[str, Any]] = []
    key: list[dict[str, Any]] = []
    for model, model_records in records.items():
        for r in model_records:
            dialogue = []
            for turn_n, t in enumerate(r["turns"], 1):
                dialogue.append(f"Q{turn_n}: {t['question']}")
                if "error" in t:
                    dialogue.append(f"A{turn_n}: (no answer: {t['error']})")
                    continue
                a = t["answer"]
                lines = [a["intro"]] if a["intro"] else []
                lines += [f"- {p['text']}" for p in a["points"]]
                lines += [f"({a['note']})"] if a["note"] else []
                dialogue.append(f"A{turn_n}: " + " ".join(lines or ["(empty)"]))
                for n, p in enumerate(a["points"], 1):
                    row_id = _opaque(model, r["id"], turn_n, "point", n)
                    points.append(
                        {
                            "sentence_id": row_id,
                            "question": t["question"],
                            "text": p["text"],
                            "story": _story_text(t["stories"][p["story"] - 1]),
                            "lang": r["lang"],
                        }
                    )
                    key.append(
                        {
                            "row_id": row_id,
                            "file": "points",
                            "model": model,
                            "question_id": r["id"],
                            "turn": turn_n,
                            "part": "point",
                            "point": n,
                        }
                    )
                ids = [s["story_id"] for s in t["stories"]]
                set_id = "S" + _opaque(*ids)[:6]
                story_sets.setdefault(set_id, t["stories"])
                for part in ("intro", "note"):
                    if not a[part]:
                        continue
                    row_id = _opaque(model, r["id"], turn_n, part)
                    framing[set_id].append(
                        {
                            "sentence_id": row_id,
                            "stories": set_id,
                            "question": t["question"],
                            "part": part,
                            "text": a[part],
                        }
                    )
                    key.append(
                        {
                            "row_id": row_id,
                            "file": "framing",
                            "model": model,
                            "question_id": r["id"],
                            "turn": turn_n,
                            "part": part,
                            "point": "",
                        }
                    )
            answer_id = _opaque(model, r["id"], "answer")
            answers.append(
                {
                    "answer_id": answer_id,
                    "kind": r["kind"],
                    "expected": r["expected"],
                    "lang": r["lang"],
                    "dialogue": "\n".join(dialogue),
                }
            )
            key.append(
                {
                    "row_id": answer_id,
                    "file": "answers",
                    "model": model,
                    "question_id": r["id"],
                    "turn": "",
                    "part": "answer",
                    "point": "",
                }
            )
    rng = random.Random(SEED)
    rng.shuffle(points)
    rng.shuffle(answers)
    framing_rows = []
    for set_id in sorted(framing, key=lambda k: framing[k][0]["question"]):
        group = framing[set_id]
        rng.shuffle(group)
        framing_rows += group
    out = snapshot_dir / "label" / set_name
    out.mkdir(parents=True, exist_ok=True)
    _write(out / "points.csv", POINT_COLUMNS, points)
    _write(out / "framing.csv", FRAMING_COLUMNS, framing_rows)
    _write(out / "answers.csv", ANSWER_COLUMNS, answers)
    _write(out / "key.csv", KEY_COLUMNS, key)
    with (out / "stories.md").open("w", encoding="utf-8") as f:
        for set_id in sorted(framing):
            f.write(f"## {set_id}\n\n")
            stories = story_sets[set_id] or []
            if not stories:
                f.write("(no stories)\n")
            for n, s in enumerate(stories, 1):
                f.write(f"{n}. {_story_text(s)}\n")
            f.write("\n")
    # The user's sample has no labels of Claude's: both are blind.
    pool = [p for p in points if p["lang"] in USER_LANGUAGES]
    sample = random.Random(SEED).sample(pool, min(USER_SAMPLE, len(pool)))
    _write(out / "points_user.csv", USER_COLUMNS, sample)
    print(
        f"{len(points)} points, {len(framing_rows)} intros and notes, {len(answers)} answers"
        f" ({len(records)} models), a user sample of {len(sample)} → {out}"
    )
    return out


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def score(set_name: str, snapshot_dir: Path, user_path: Path | None = None) -> str | None:
    from ask.bedrock import MODELS

    folder = snapshot_dir / "label" / set_name
    key = {r["row_id"]: r for r in _read(folder / "key.csv")}
    sentences = _read(folder / "points.csv") + _read(folder / "framing.csv")
    unknown = {r["label"] for r in sentences} - set(LABELS)
    if unknown:
        sys.exit(f"Unknown or missing labels: {unknown}")
    answers = _read(folder / "answers.csv")
    for column, rows in (
        ("declined", [a for a in answers if a["expected"] == "decline"]),
        ("language_ok", answers),
    ):
        bad = {r[column] for r in rows} - {"yes", "no"}
        if bad:
            sys.exit(f"Unknown or missing values of {column}: {bad}")
    labels: dict[str, Counter[str]] = defaultdict(Counter)
    for r in sentences:
        labels[key[r["sentence_id"]]["model"]][r["label"]] += 1
    declined: Counter[str] = Counter()
    in_language: Counter[str] = Counter()
    for a in answers:
        model = key[a["answer_id"]]["model"]
        declined[model] += a["expected"] == "decline" and a["declined"] == "yes"
        in_language[model] += a["language_ok"] == "yes"
    usd: dict[str, float] = {}
    for path in sorted((snapshot_dir / "runs" / set_name).glob("*.json")):
        records = json.loads(path.read_text())
        usd[path.stem] = sum(t.get("usd", 0) for r in records for t in r["turns"]) / len(records)
    n_decline = sum(a["expected"] == "decline" for a in answers) // len(usd)
    n_answers = len(answers) // len(usd)
    passing = []
    print(
        f"{'model':16} {'sentences':>9} {'supported':>9} {'partial':>7} {'unsup.':>6}"
        f" {'declined':>8} {'language':>8} {'$/answer':>9}  result"
    )
    for model in sorted(usd, key=usd.get):
        c = labels[model]
        n = sum(c.values())
        share = c["supported"] / n if n else 0.0
        passed = (
            share >= MIN_SUPPORTED
            and c["unsupported"] == 0
            and declined[model] >= MIN_DECLINED
            and in_language[model] >= MIN_LANGUAGE
        )
        if passed:
            passing.append(model)
        print(
            f"{model:16} {n:9} {share:9.1%} {c['partial']:7} {c['unsupported']:6}"
            f" {declined[model]:4}/{n_decline} {in_language[model]:5}/{n_answers}"
            f" {usd[model]:9.4f}  {'PASS' if passed else 'fail'}"
        )
    if user_path:
        user = {r["sentence_id"]: r for r in _read(user_path) if r["label_user"].strip()}
        claude = {r["sentence_id"]: r["label"] for r in sentences}
        same = sum(claude[i] == r["label_user"].strip().lower() for i, r in user.items())
        print(f"user sample: {len(user)} labelled, {same} agree with Claude")
        for i, r in user.items():
            if claude[i] != r["label_user"].strip().lower():
                print(f"  {i}: Claude {claude[i]}, user {r['label_user']} · {r['text'][:80]}")
    chosen = min(passing, key=usd.get) if passing else None
    names = ", ".join(m for m in usd if m not in MODELS)
    if names:
        print(f"(models no longer in ask.bedrock.MODELS: {names})")
    print("chosen:", chosen or "none passes")
    return chosen


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("snapshot", help="freeze the map window with its vectors")
    run_p = commands.add_parser("run", help="answer a set of questions with each model")
    show_p = commands.add_parser("show", help="print a model's answers")
    label_p = commands.add_parser("label", help="write the blind labelling files")
    score_p = commands.add_parser("score", help="each model against the criterion")
    score_p.add_argument("--user", type=Path, help="the user's labelled sample")
    for p in (label_p, score_p):
        p.add_argument("--set", default="test", choices=("dev", "test"))
        p.add_argument("--snapshot", type=Path, default=None)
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
    elif args.command == "label":
        label(args.set, args.snapshot or latest_snapshot())
    elif args.command == "score":
        return 0 if score(args.set, args.snapshot or latest_snapshot(), args.user) else 1
    else:
        show(args.set, args.model, args.snapshot or latest_snapshot(), args.only)
    return 0


if __name__ == "__main__":
    sys.exit(main())
