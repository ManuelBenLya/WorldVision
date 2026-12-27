"""The router check (``PROTOCOL.md``, "Router check"): does a new ``ask/ROUTER.md`` read
broad questions as news, still refuse the rest, and leave the first 50 questions alone?

1. ``run --set dev|test|first --prompt FILE --name NAME`` routes every question of the set
   ``--repeats`` times with the prompt in FILE, searches its stories and writes
   ``<snapshot>/runs/routes/<set>-<name>.json``. ``first`` is ``questions.csv``.
2. ``score --set dev|test --name NAME`` counts the questions routed as expected.
3. ``compare --old NAME --new NAME`` sets the first 50 questions of two prompts side by
   side, against how much the old one differs from itself.

Run it as ``python -m validation.ask.routes``.
"""

from __future__ import annotations

import argparse
import csv
import json
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path
from statistics import mean
from typing import Any

from validation.ask.__main__ import HERE, latest_snapshot, questions

MAX_USD = 0.25
WORKERS = 4
FIELDS = ("countries", "continents", "news_types", "days_from", "days_to")


def _history(index, snapshot_dir: Path, question_id: str) -> list[Any]:
    """The turn before a follow-up: its question and the stories Kimi K3.1 cited."""
    from ask.router import Turn

    records = json.loads((snapshot_dir / "runs" / "test" / "kimi-k3.1.json").read_text())
    records += json.loads((snapshot_dir / "runs" / "dev" / "kimi-k3.1.json").read_text())
    first = next(r for r in records if r["id"] == question_id)["turns"][0]
    stories = first["stories"]
    ids = dict.fromkeys(stories[p["story"] - 1]["story_id"] for p in first["answer"]["points"])
    return [Turn(first["question"], tuple(index.by_ids(list(ids))))]


def cases(set_name: str, index, snapshot_dir: Path) -> list[dict[str, Any]]:
    if set_name != "first":
        with (HERE / "router_questions.csv").open(encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r["set"] == set_name]
        return [
            {**r, "history": _history(index, snapshot_dir, r["after"]) if r["after"] else []}
            for r in rows
        ]
    out = []
    for q in questions("test") + questions("dev"):
        turns = [t.strip() for t in q["turns"].split("||")]
        out.append({"id": q["id"], "question": turns[0], "history": []})
        if len(turns) > 1:
            history = _history(index, snapshot_dir, q["id"])
            out.append({"id": f"{q['id']}-2", "question": turns[1], "history": history})
    return out


def run(set_name: str, prompt: Path, name: str, repeats: int, snapshot_dir: Path) -> None:
    from ask import router
    from ask.bedrock import Bedrock
    from ask.chat import find_stories
    from ask.index import StoryIndex

    index = StoryIndex.from_parquet(str(snapshot_dir / "index.parquet"))
    bedrock = Bedrock(max_usd=MAX_USD)
    router._TEMPLATE = prompt.read_text()

    def one(case: dict[str, Any]) -> dict[str, Any]:
        try:
            route = router.route(bedrock, index, case["history"], case["question"])
        except ValueError as exc:
            return {"kind": "error", "error": str(exc), "stories": []}
        stories = find_stories(bedrock, index, route, case["history"])
        query = {f: getattr(route.query, f) for f in (*FIELDS, "search")}
        return {
            "kind": route.kind,
            "language": route.language,
            **query,
            "refs": route.refs,
            "stories": [s.story_id for s in stories],
        }

    todo = cases(set_name, index, snapshot_dir)
    with ThreadPoolExecutor(WORKERS) as pool:
        runs = list(pool.map(one, [c for c in todo for _ in range(repeats)]))
    records = [
        {
            "id": c["id"],
            "question": c["question"],
            "expected": c.get("expected"),
            "runs": runs[i * repeats : (i + 1) * repeats],
        }
        for i, c in enumerate(todo)
    ]
    path = snapshot_dir / "runs" / "routes" / f"{set_name}-{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, indent=1, ensure_ascii=False))
    print(f"{len(todo)} questions x {repeats}, ${bedrock.usd:.4f} → {path}")


def _load(snapshot_dir: Path, set_name: str, name: str) -> list[dict[str, Any]]:
    path = snapshot_dir / "runs" / "routes" / f"{set_name}-{name}.json"
    return json.loads(path.read_text())


def _refused(kind: str) -> bool:
    return kind in ("off_topic", "out_of_window")


def score(set_name: str, name: str, snapshot_dir: Path) -> None:
    right = {"news": [], "refused": []}
    for r in _load(snapshot_dir, set_name, name):
        expected = "refused" if _refused(r["expected"]) else "news"
        hits = sum(
            _refused(x["kind"]) if expected == "refused" else x["kind"] == "news" for x in r["runs"]
        )
        ok = 2 * hits > len(r["runs"])
        right[expected].append(ok)
        kinds = ", ".join(x["kind"] for x in r["runs"])
        print(f"{'ok  ' if ok else 'FAIL'} {r['id']} {expected:8} {kinds:36} {r['question']}")
    for expected, oks in right.items():
        print(f"{name} · {expected}: {sum(oks)} of {len(oks)}")


def _alike(a: dict[str, Any], b: dict[str, Any]) -> float:
    """The share of stories two routes have in common (Jaccard; two refusals are alike)."""
    x, y = set(a["stories"]), set(b["stories"])
    return len(x & y) / len(x | y) if x | y else 1.0


def compare(old: str, new: str, snapshot_dir: Path) -> None:
    within, between, moved = [], [], []
    for a, b in zip(
        _load(snapshot_dir, "first", old), _load(snapshot_dir, "first", new), strict=True
    ):
        same = mean(_alike(x, y) for x, y in combinations(a["runs"], 2))
        across = mean(_alike(x, y) for x in a["runs"] for y in b["runs"])
        within.append(same)
        between.append(across)
        refused = [2 * sum(_refused(x["kind"]) for x in r["runs"]) > len(r["runs"]) for r in (a, b)]
        if refused[0] != refused[1]:
            moved.append(a["id"])
        if refused[0] != refused[1] or across < same - 0.05:
            print(f"{a['id']:6} old/old {same:.2f} old/new {across:.2f}  {a['question']}")
            for label, r in ((old, a), (new, b)):
                for x in r["runs"]:
                    shown = {k: v for k, v in x.items() if k not in ("stories", "language") and v}
                    print(f"         {label}: {len(x['stories'])} stories {shown}")
    print(f"answered or refused differently: {moved or 'none'}")
    print(f"stories in common: old/old {mean(within):.3f}, old/new {mean(between):.3f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    run_p = commands.add_parser("run")
    run_p.add_argument("--set", choices=("dev", "test", "first"), required=True)
    run_p.add_argument("--prompt", type=Path, required=True)
    run_p.add_argument("--name", required=True)
    run_p.add_argument("--repeats", type=int, default=3)
    score_p = commands.add_parser("score")
    score_p.add_argument("--set", choices=("dev", "test"), required=True)
    score_p.add_argument("--name", required=True)
    compare_p = commands.add_parser("compare")
    compare_p.add_argument("--old", required=True)
    compare_p.add_argument("--new", required=True)
    args = parser.parse_args()
    snapshot_dir = latest_snapshot()
    if args.command == "run":
        run(args.set, args.prompt, args.name, args.repeats, snapshot_dir)
    elif args.command == "score":
        score(args.set, args.name, snapshot_dir)
    else:
        compare(args.old, args.new, snapshot_dir)


if __name__ == "__main__":
    main()
