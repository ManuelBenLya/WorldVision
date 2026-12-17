"""Faithfulness of the country summaries (ADR-0013): does each sentence say only what the
headlines it cites say?

1. ``generate --day YYYY-MM-DD`` summarizes the top countries of an index day from the
   real stories on Athena (the dbt analysis ``country_summary_inputs`` compiled with
   ``summary_day``, nothing written to the lake) and keeps the inputs and the answers in
   the work directory. It needs AWS and the variables ``make parity`` sets
   (WORLDVISION_LAKE_URI, WORLDVISION_ATHENA_WORKGROUP).
2. ``sentences --days …`` writes every sentence with the headlines of the stories it cites
   to a CSV, shuffled, without the country's other stories or the model: the labels are
   given blind.
3. Each sentence gets a label: ``supported`` (every fact is in the cited headlines),
   ``partial`` (one detail is not: a role, a number, a claim written as a fact) or
   ``unsupported`` (it states something no cited headline says). Claude labels every
   sentence; the user labels a sample of 50 in a file of its own, without Claude's
   labels (``<out>_user.csv``), which measures how far the two agree.
4. ``score <gold.csv> [--user <sample.csv>]`` reports the shares and the pre-registered
   criterion: at least 95% supported, and no unsupported sentence in the summaries of the
   top 10 countries.

Run it as ``python -m validation.summaries``. The labelled sentences are in this folder:
``sentences_tuning.csv`` (index days 2026-12-15 and 2026-12-16, the first prompt) and
``sentences_measure.csv`` (2026-12-14, the adjusted prompt). Both failed (ADR-0013).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = Path.home() / ".cache" / "worldvision-summaries"
LABELS = ("supported", "partial", "unsupported")
USER_SAMPLE = 50
SEED = 13
CSV_COLUMNS = (
    "sentence_id",
    "country_rank",
    "text",
    "cited_headlines",
    "label",
    "label_user",
    "note",
)
USER_COLUMNS = ("sentence_id", "text", "cited_headlines", "label_user")


def compiled_inputs_sql(day: str) -> str:
    """The analysis country_summary_inputs for an index day, compiled for Athena."""
    target = WORK / "dbt-target"
    result = subprocess.run(
        [
            str(Path(sys.executable).parent / "dbt"),
            "--no-use-colors",
            "compile",
            "--project-dir",
            str(ROOT / "transform"),
            "--profiles-dir",
            str(ROOT / "transform"),
            "--target",
            "aws",
            "--target-path",
            str(target),
            "-s",
            "country_summary_inputs",
            "--vars",
            json.dumps({"summary_day": day}),
        ],
        capture_output=True,
        text=True,
        env=os.environ | {"WORLDVISION_DATA_DIR": str(ROOT / "data")},
    )
    if result.returncode:
        sys.exit(f"dbt compile failed:\n{result.stdout[-4000:]}")
    path = next(target.glob("compiled/**/country_summary_inputs.sql"))
    return path.read_text()


def generate(day: str, *, max_usd: float, effort: str) -> Path:
    import boto3

    from serving.athena import Athena
    from validation.summaries.summarizer import INPUT_COLUMNS, Summarizer, group_inputs

    athena = Athena(os.environ["WORLDVISION_ATHENA_WORKGROUP"], boto3.client("athena"))
    columns = ", ".join(f"cast({c} as varchar)" for c in ("country_rank", *INPUT_COLUMNS))
    rows = athena.rows(
        f"select {columns} from ({compiled_inputs_sql(day)}) as i "
        "order by country_rank, part, story_rank, headline_rank"
    )
    ranks = {row[1]: int(row[0]) for row in rows}
    countries = group_inputs(row[1:] for row in rows)
    summarizer = Summarizer(max_usd=max_usd, reasoning_effort=effort)
    summaries = {s.country.country_iso3: s for s in summarizer.summarize_all(countries)}
    out = {
        "day": day,
        "model": summarizer.model.model_id,
        "reasoning_effort": effort,
        "usd": round(summarizer.usd, 4),
        "calls": summarizer.calls,
        "retries": summarizer.retries,
        "failed": summarizer.errors,
        "countries": [
            {
                "country_iso3": c.country_iso3,
                "country_name": c.country_name,
                "country_rank": ranks[c.country_iso3],
                "stories": [
                    {
                        "number": s.number,
                        "part": s.part,
                        "type": s.type_name,
                        "day": s.day,
                        "n_headlines": s.n_headlines,
                        "headlines": s.headlines,
                    }
                    for s in c.stories
                ],
                "summary": None
                if c.country_iso3 not in summaries
                else {
                    part: [{"text": s.text, "cites": list(s.cites)} for s in sentences]
                    for part, sentences in summaries[c.country_iso3].parts.items()
                },
            }
            for c in countries
        ],
    }
    WORK.mkdir(parents=True, exist_ok=True)
    path = WORK / f"{day}.json"
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(
        f"{day}: {len(summaries)}/{len(countries)} countries, {summarizer.calls} calls, "
        f"{summarizer.retries} retries, {summarizer.errors} failed, ${summarizer.usd:.4f} → {path}"
    )
    return path


def sentences(days: list[str], out: Path) -> None:
    rows = []
    for day in days:
        data = json.loads((WORK / f"{day}.json").read_text())
        for country in data["countries"]:
            if not country["summary"]:
                continue
            stories = {s["number"]: s for s in country["stories"]}
            for part, items in country["summary"].items():
                for n, item in enumerate(items, 1):
                    cited = " || ".join(" / ".join(stories[c]["headlines"]) for c in item["cites"])
                    rows.append(
                        {
                            "sentence_id": f"{day}-{country['country_iso3']}-{part}-{n}",
                            "country_rank": country["country_rank"],
                            "text": item["text"],
                            "cited_headlines": cited,
                            "label": "",
                            "label_user": "",
                            "note": "",
                        }
                    )
    random.Random(SEED).shuffle(rows)
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    # The user's sample goes to a file of its own, without Claude's labels: both are blind.
    sample = random.Random(SEED).sample(rows, min(USER_SAMPLE, len(rows)))
    user_out = out.with_name(f"{out.stem}_user.csv")
    with user_out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=USER_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(sample)
    print(f"{len(rows)} sentences → {out}; a sample of {len(sample)} → {user_out}")


def score(path: Path, user_path: Path | None = None) -> bool:
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    if user_path:
        with user_path.open(newline="") as f:
            user_labels = {
                r["sentence_id"]: r["label_user"].strip().lower() for r in csv.DictReader(f)
            }
        for r in rows:
            r["label_user"] = user_labels.get(r["sentence_id"], r["label_user"])
    labels = Counter(r["label"] for r in rows)
    unknown = set(labels) - set(LABELS)
    if unknown:
        sys.exit(f"Unknown or missing labels: {unknown}")
    n = len(rows)
    for label in LABELS:
        print(f"{label:12} {labels[label]:4}  {labels[label] / n:6.1%}")
    top10 = [r for r in rows if int(r["country_rank"]) <= 10 and r["label"] == "unsupported"]
    print(f"unsupported in the top 10 countries: {len(top10)}")
    user = [r for r in rows if r["label_user"] in LABELS]
    if user:
        same = sum(r["label_user"] == r["label"] for r in user)
        print(
            f"user sample: {len(user)} labelled, {same} agree with Claude ({same / len(user):.0%})"
        )
        for r in user:
            if r["label_user"] != r["label"]:
                print(f"  {r['sentence_id']}: Claude {r['label']}, user {r['label_user']}")
    passed = labels["supported"] / n >= 0.95 and not top10
    print("criterion (≥95% supported, 0 unsupported in the top 10):", "PASS" if passed else "FAIL")
    return passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    gen = commands.add_parser("generate", help="summarize an index day's top countries")
    gen.add_argument("--day", required=True)
    gen.add_argument("--max-usd", type=float, default=0.25)
    gen.add_argument("--effort", default="medium", choices=("low", "medium", "high"))
    sen = commands.add_parser("sentences", help="the sentences to label, shuffled")
    sen.add_argument("--days", nargs="+", required=True)
    sen.add_argument("--out", type=Path, default=WORK / "sentences.csv")
    sco = commands.add_parser("score", help="shares and criterion of a labelled CSV")
    sco.add_argument("gold", type=Path)
    sco.add_argument("--user", type=Path, help="the user's labelled sample, merged in")
    args = parser.parse_args(argv)
    if args.command == "generate":
        generate(args.day, max_usd=args.max_usd, effort=args.effort)
    elif args.command == "sentences":
        sentences(args.days, args.out)
    else:
        return 0 if score(args.gold, args.user) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
