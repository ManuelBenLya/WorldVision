"""Map headlines classified by an LLM on Amazon Bedrock (ADR-0009).

A map story takes a colour only when its headline and its actors agree (ADR-0008).
ADR-0009 measured gpt-oss-120b against the word list that reads the headline: 75% of
the default map's coloured points had the right colour, against 49%. This module asks
the model.

- The transformation lists the stories that need a class (``int_map__classify_pending``):
  a headline, an event between political actors, and no class yet. The newest come
  first.
- ``classify_pending`` asks the model in batches of 50. It writes the answers to the lake
  as ``bronze/headline_classes/date=<day>/<time>.parquet``.
- Each story is classified once: answers can vary between runs, so they are kept, not
  recomputed.
- dbt applies the classes in ``mart_map_stories`` behind the same actor test. A story
  without a class keeps the word list's colour.

The prompt is the one ADR-0009 measured (``RUBRIC.md`` plus the answer format), and
``tests/test_headlines.py`` pins its fingerprint. Changing the prompt voids the
measurement.
"""

from __future__ import annotations

import csv
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa

from ingestion.lake import Lake

log = logging.getLogger(__name__)

TABLE = "headline_classes"
COLUMNS = ("story_key", "title", "label", "model")
INGESTED_AT = "_ingested_at"

CLASSES = ("conflict", "protest", "cooperation", "talk", "other")

REGION = "eu-west-1"
BATCH = 50
# Headlines the model did not answer are asked again in smaller batches, twice. Any left
# after that wait for the next run.
RETRY_BATCHES = (10, 10)

# The stories that need a class, newest first (schema: "<prefix>intermediate").
PENDING_SQL = """select story_key, title
from {schema}.int_map__classify_pending
order by last_seen desc, story_key
limit {limit}"""


@dataclass(frozen=True)
class Model:
    model_id: str
    usd_in: float  # per million tokens, on demand in eu-west-1 (2026-12)
    usd_out: float
    reasoning: bool = False


GPT_OSS_120B = Model("openai.gpt-oss-120b-1:0", 0.180, 0.700, reasoning=True)

INSTRUCTIONS = (
    Path(__file__).with_name("RUBRIC.md").read_text()
    + """
You get numbered news headlines. Label each one with exactly one of: conflict, protest,
cooperation, talk, other. Judge what the headline reports, not the words it uses. Answer
with one line per headline, "<number>: <label>", and nothing else."""
)

ANSWER = re.compile(r"^\W*(\d+)\s*[:.)-]\s*(?:\d+\s*[:.)-]\s*)?\**([a-z]+)", re.M)


def parse_answer(answer: str, n_titles: int) -> dict[int, str]:
    """Labels by 1-based position. Positions the answer did not cover are missing."""
    return {
        int(n): label
        for n, label in ANSWER.findall(answer.lower())
        if label in CLASSES and 1 <= int(n) <= n_titles
    }


class SpendCapReached(RuntimeError):
    pass


class HeadlineClassifier:
    """Asks the model about headlines, and stops before a run could spend more than
    ``max_usd``."""

    def __init__(
        self,
        model: Model = GPT_OSS_120B,
        *,
        max_usd: float,
        client: Any = None,
        workers: int = 4,
    ) -> None:
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "bedrock-runtime",
                region_name=REGION,
                config=Config(retries={"max_attempts": 4, "mode": "adaptive"}, read_timeout=120),
            )
        self.model, self.client, self.max_usd, self.workers = model, client, max_usd, workers
        self.usd = 0.0
        self.calls = 0
        self.errors = 0
        self.capped = False
        self._lock = threading.Lock()

    def cost(self, tokens_in: int, tokens_out: int) -> float:
        return (tokens_in * self.model.usd_in + tokens_out * self.model.usd_out) / 1e6

    def ask(self, titles: list[str]) -> dict[int, str]:
        text = "\n".join(f"{n}: {t}" for n, t in enumerate(titles, 1))
        max_out = 12 * len(titles) + (4000 if self.model.reasoning else 0)
        # The worst case (about 2 characters a token in, every output token used) is
        # reserved before the call, so concurrent calls cannot overshoot the cap together.
        worst = self.cost(len(INSTRUCTIONS + text) // 2, max_out)
        with self._lock:
            if self.usd + worst > self.max_usd:
                self.capped = True
                raise SpendCapReached(f"${self.usd:.4f} spent, cap ${self.max_usd:.2f}")
            self.usd += worst
        request: dict[str, Any] = {
            "modelId": self.model.model_id,
            "system": [{"text": INSTRUCTIONS}],
            "messages": [{"role": "user", "content": [{"text": text}]}],
            "inferenceConfig": {"maxTokens": max_out, "temperature": 0},
        }
        if self.model.reasoning:
            request["additionalModelRequestFields"] = {"reasoning_effort": "low"}
        try:
            response = self.client.converse(**request)
        except Exception:
            with self._lock:
                self.usd -= worst
            raise
        usage = response["usage"]
        with self._lock:
            self.usd += self.cost(usage["inputTokens"], usage["outputTokens"]) - worst
            self.calls += 1
        answer = "\n".join(
            block["text"] for block in response["output"]["message"]["content"] if "text" in block
        )
        return parse_answer(answer, len(titles))

    def classify(self, rows: list[tuple[str, str]]) -> dict[str, str]:
        """rows: (story_key, title). Returns story_key → label for every headline the model
        answered. A failed call is logged and its headlines wait for the next run."""
        got: dict[str, str] = {}

        def run(chunk: list[tuple[str, str]]) -> None:
            try:
                labels = self.ask([title for _, title in chunk])
            except SpendCapReached:
                return
            except Exception as exc:  # throttling, timeouts, a model outage
                with self._lock:
                    self.errors += 1
                log.warning("Bedrock call for %d headlines failed: %s", len(chunk), exc)
                return
            for n, (story_key, _) in enumerate(chunk, 1):
                if n in labels:
                    got[story_key] = labels[n]

        for size in (BATCH, *RETRY_BATCHES):
            todo = [row for row in rows if row[0] not in got]
            if not todo or self.capped:
                break
            chunks = [todo[i : i + size] for i in range(0, len(todo), size)]
            with ThreadPoolExecutor(self.workers) as pool:
                list(pool.map(run, chunks))
        return got


def classes_table(
    rows: list[tuple[str, str, str]], model_id: str, ingested_at: datetime
) -> pa.Table:
    """rows: (story_key, title, label). Text columns, as in the rest of bronze, plus the
    time the classes were written."""
    columns = {
        "story_key": [r[0] for r in rows],
        "title": [r[1] for r in rows],
        "label": [r[2] for r in rows],
        "model": [model_id] * len(rows),
    }
    schema = pa.schema(
        [(name, pa.string()) for name in COLUMNS] + [(INGESTED_AT, pa.timestamp("us", tz="UTC"))]
    )
    return pa.table({**columns, INGESTED_AT: [ingested_at] * len(rows)}, schema=schema)


def write_classes(
    lake: Lake, rows: list[tuple[str, str, str]], model_id: str, now: datetime
) -> str | None:
    """Write one run's classes; returns the file's location, or None if there are none."""
    if not rows:
        return None
    key = f"bronze/{TABLE}/date={now:%Y-%m-%d}/{now:%Y%m%d%H%M%S}.parquet"
    lake.write_parquet(classes_table(rows, model_id, now), key)
    return lake.location(key)


def classify_pending(
    pending: list[tuple[str, str]],
    lake: Lake,
    classifier: HeadlineClassifier,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Classify the pending stories (story_key, title) and write the answers to the lake."""
    now = now or datetime.now(UTC)
    labels = classifier.classify(pending)
    titles = dict(pending)
    rows = [(key, titles[key], label) for key, label in labels.items()]
    location = write_classes(lake, rows, classifier.model.model_id, now)
    summary = {
        "pending": len(pending),
        "classified": len(labels),
        "calls": classifier.calls,
        "failed_calls": classifier.errors,
        "spend_capped": classifier.capped,
        "usd": round(classifier.usd, 4),
        "file": location,
    }
    log.info("Headline classes: %s", summary)
    return summary


def load_file(path: Path, lake: Lake, *, now: datetime | None = None) -> str | None:
    """Classes from a CSV (story_key, title, label) into the lake: test fixtures."""
    with path.open(newline="") as f:
        rows = [(r["story_key"], r["title"], r["label"]) for r in csv.DictReader(f)]
    return write_classes(lake, rows, "fixture", now or datetime.now(UTC))
