"""Label headlines with an LLM on Bedrock (Converse API, eu-west-1).

A teacher labels the training stories for the students, and the dev/test stories for
choosing a teacher; the chosen one also runs on the evaluation pool as a candidate of its
own. The prompt is ``RUBRIC_COLOURS.md``, the definitions Claude labelled the gold sets
with; the pipeline ran it from 2026-12-12 until ADR-0011 replaced it with news types.

Every call's tokens are priced with a 25% margin over the public on-demand rates
(eu-west-1, 2026-12) and added to ``spend.json`` in the work folder; the script stops
before a call could take the total past ``--cap`` dollars.

    python -m validation.classifier.teacher --model nova-pro --part labelled
    python -m validation.classifier.teacher --model nova-pro --part pool-2026-12-10 --supported
"""

from __future__ import annotations

import argparse
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import boto3
import duckdb
from botocore.config import Config

from validation.classifier.common import CLASSES, save_predictions, work_file

REGION = "eu-west-1"
MARGIN = 1.25
BATCH = 50

INSTRUCTIONS = (
    Path(__file__).with_name("RUBRIC_COLOURS.md").read_text()
    + """
You get numbered news headlines. Label each one with exactly one of: conflict, protest,
cooperation, talk, other. Judge what the headline reports, not the words it uses. Answer
with one line per headline, "<number>: <label>", and nothing else."""
)

ANSWER = re.compile(r"^\W*(\d+)\s*[:.)-]\s*(?:\d+\s*[:.)-]\s*)?\**([a-z]+)", re.M)


@dataclass(frozen=True)
class Model:
    model_id: str
    usd_in: float  # per million tokens
    usd_out: float
    reasoning: bool = False


MODELS = {
    "nova-micro": Model("eu.amazon.nova-micro-v1:0", 0.040, 0.160),
    "nova-2-lite": Model("eu.amazon.nova-2-lite-v1:0", 0.340, 2.870),
    "nova-pro": Model("eu.amazon.nova-pro-v1:0", 0.920, 3.680),
    "gpt-oss-120b": Model("openai.gpt-oss-120b-1:0", 0.180, 0.700, reasoning=True),
    "qwen3-next-80b": Model("qwen.qwen3-next-80b-a3b", 0.168, 1.440),
}


class Ledger:
    """Bedrock spend across runs, with a hard cap."""

    def __init__(self, cap: float) -> None:
        self.path = work_file("spend.json")
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {"usd": 0.0}
        self.cap = cap
        self.lock = threading.Lock()

    def check(self, worst_case: float) -> None:
        if self.data["usd"] + worst_case > self.cap:
            raise SystemExit(f"stopping: ${self.data['usd']:.4f} spent, cap ${self.cap:.2f}")

    def add(self, name: str, usd: float) -> None:
        with self.lock:
            self.data["usd"] += usd
            self.data[name] = self.data.get(name, 0.0) + usd
            self.path.write_text(json.dumps(self.data, indent=1))


class Teacher:
    def __init__(self, name: str, ledger: Ledger) -> None:
        self.name, self.model, self.ledger = name, MODELS[name], ledger
        self.client = boto3.client(
            "bedrock-runtime",
            region_name=REGION,
            config=Config(retries={"max_attempts": 8, "mode": "adaptive"}, read_timeout=300),
        )

    def cost(self, tokens_in: int, tokens_out: int) -> float:
        m = self.model
        return MARGIN * (tokens_in * m.usd_in + tokens_out * m.usd_out) / 1e6

    def ask(self, titles: list[str]) -> dict[int, str]:
        """Labels by 1-based position; positions the answer did not cover are missing."""
        text = "\n".join(f"{n}: {t}" for n, t in enumerate(titles, 1))
        max_out = 12 * len(titles) + (4000 if self.model.reasoning else 0)
        self.ledger.check(self.cost(len(INSTRUCTIONS + text) // 2, max_out))
        request = {
            "modelId": self.model.model_id,
            "system": [{"text": INSTRUCTIONS}],
            "messages": [{"role": "user", "content": [{"text": text}]}],
            "inferenceConfig": {"maxTokens": max_out, "temperature": 0},
        }
        if self.model.reasoning:
            request["additionalModelRequestFields"] = {"reasoning_effort": "low"}
        response = self.client.converse(**request)
        usage = response["usage"]
        self.ledger.add(self.name, self.cost(usage["inputTokens"], usage["outputTokens"]))
        answer = "\n".join(
            block["text"] for block in response["output"]["message"]["content"] if "text" in block
        ).lower()
        return {
            int(n): label
            for n, label in ANSWER.findall(answer)
            if label in CLASSES and 1 <= int(n) <= len(titles)
        }

    def label(self, rows: list[tuple[str, str]], workers: int) -> list[tuple[str, str, float]]:
        """rows: (story_id, title). Unparsed headlines are asked again 10 at a time; any
        left after that get 'other' with score 0."""
        got: dict[str, str] = {}

        def run(chunk: list[tuple[str, str]]) -> None:
            labels = self.ask([t for _, t in chunk])
            for n, (story_id, _) in enumerate(chunk, 1):
                if n in labels:
                    got[story_id] = labels[n]

        for size in (BATCH, 10, 10):
            todo = [r for r in rows if r[0] not in got]
            if not todo:
                break
            chunks = [todo[i : i + size] for i in range(0, len(todo), size)]
            with ThreadPoolExecutor(workers) as pool:
                list(pool.map(run, chunks))
        return [(s, got.get(s, "other"), 1.0 if s in got else 0.0) for s, _ in rows]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--model", choices=sorted(MODELS), required=True)
    parser.add_argument("--part", required=True, help="labelled, train or pool-<day>")
    parser.add_argument(
        "--supported",
        action="store_true",
        help="only stories with an event between political actors",
    )
    parser.add_argument("--limit", type=int, help="first N stories only (a cost probe)")
    parser.add_argument("--cap", type=float, default=5.0, help="total Bedrock spend, dollars")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    where = (
        "where actors_conflict or actors_protest or actors_cooperation" if args.supported else ""
    )
    limit = f"limit {args.limit}" if args.limit else ""
    rows = duckdb.sql(f"""select story_id, title from '{work_file(args.part + ".parquet")}'
        {where} order by hash(story_id) {limit}""").fetchall()
    ledger = Ledger(args.cap)
    before = ledger.data["usd"]
    start = time.perf_counter()
    preds = Teacher(args.model, ledger).label(rows, args.workers)
    part = (
        args.part
        + ("-supported" if args.supported else "")
        + (f"-{args.limit}" if args.limit else "")
    )
    path = save_predictions(f"teacher-{args.model}", part, preds)
    spent = ledger.data["usd"] - before
    unparsed = sum(1 for p in preds if p[2] == 0.0)
    print(
        f"{args.model} {part}: {len(preds)} headlines in {time.perf_counter() - start:.0f} s, "
        f"{unparsed} unparsed, ${spent:.4f} (${1000 * spent / max(len(preds), 1):.4f} per 1,000), "
        f"total spend ${ledger.data['usd']:.4f} -> {path.name}"
    )


if __name__ == "__main__":
    main()
