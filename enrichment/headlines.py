"""Map headlines read by an LLM on Amazon Bedrock: each story's type and place (ADR-0011).

GDELT codes events in any sentence of an article and places them wherever a sentence
points, so the map cannot take a story's colour or place from its events alone (ADR-0008,
ADR-0009). The model reads the headline instead.

- The transformation lists the stories that have a headline and no label yet
  (``int_map__classify_pending``), newest first.
- ``classify_pending`` asks the model in batches of 50. For each headline it gets a news
  type (``NEWS_TYPES``: three that colour the map, the others grey and named, and
  ``no_headline`` for titles that are not headlines) and a place: the country where the
  story happens, ``global`` when it happens nowhere in particular, or none when the
  headline does not say. It writes the answers to the lake as
  ``bronze/headline_labels/date=<day>/<time>.parquet``.
- Each story is labelled once: answers can vary between runs, so they are kept, not
  recomputed.
- dbt applies the labels in ``mart_map_stories``. A story without a label yet keeps the
  word list's colour (ADR-0008).

The prompt is ``RUBRIC.md`` plus the answer format, and ``tests/test_headlines.py`` pins its
fingerprint. Changing the prompt voids the measurement of ADR-0011.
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

TABLE = "headline_labels"
COLUMNS = ("story_key", "title", "news_type", "place", "model")
INGESTED_AT = "_ingested_at"

COLOURED_TYPES = ("conflict", "protest", "cooperation")
NEWS_TYPES = (
    *COLOURED_TYPES,
    "politics",
    "economy",
    "crime_justice",
    "disasters",
    "health",
    "science_tech",
    "environment",
    "sport",
    "culture",
    "society",
    "other",
    # An outlet's or a page's name, a date, a list: the map leaves these out.
    "no_headline",
)
GLOBAL = "global"

REGION = "eu-west-1"
BATCH = 50
# Headlines the model did not answer are asked again in smaller batches, twice. Any left
# after that wait for the next run.
RETRY_BATCHES = (10, 10)

# The stories that need a label, newest first (schema: "<prefix>intermediate").
PENDING_SQL = """select story_key, title
from {schema}.int_map__classify_pending
order by last_seen desc, story_key
limit {limit}"""


@dataclass(frozen=True)
class Model:
    model_id: str
    usd_in: float  # per million tokens in eu-west-1 (2026-12), for the tier below
    usd_out: float
    reasoning: bool = False
    # Bedrock's flex tier: half the on-demand price, for work that can wait a little.
    flex: bool = False


MODELS = {
    "gpt-oss-120b": Model("openai.gpt-oss-120b-1:0", 0.180, 0.700, reasoning=True),
    "gpt-oss-120b-flex": Model("openai.gpt-oss-120b-1:0", 0.090, 0.350, reasoning=True, flex=True),
    "gpt-oss-20b": Model("openai.gpt-oss-20b-1:0", 0.080, 0.350, reasoning=True),
    "gpt-oss-20b-flex": Model("openai.gpt-oss-20b-1:0", 0.040, 0.175, reasoning=True, flex=True),
    "nova-micro": Model("eu.amazon.nova-micro-v1:0", 0.040, 0.160),
    "nova-lite": Model("eu.amazon.nova-lite-v1:0", 0.069, 0.276),
}
DEFAULT_MODEL = "gpt-oss-120b-flex"

INSTRUCTIONS = (
    Path(__file__).with_name("RUBRIC.md").read_text()
    + f"""
## Answer

You get numbered news headlines. Answer with one line per headline,
"<number>: <type> | <place>", and nothing else. The type is one of: {", ".join(NEWS_TYPES)}.
The place is an ISO 3166-1 alpha-3 code, global or none."""
)

ANSWER = re.compile(
    r"^\W*(\d+)\s*[:.)-]\s*\**([a-z_]+)\**(?:\s*[|,;/]\s*\**([a-z]{3}|global)\b)?", re.M
)


def parse_answer(answer: str, n_titles: int) -> dict[int, tuple[str, str | None]]:
    """(type, place) by 1-based position: the place is an upper-case ISO-3 code, "global",
    or None. Positions the answer did not cover, or covered with an unknown type, are
    missing."""
    return {
        int(n): (news_type, None if not place else GLOBAL if place == GLOBAL else place.upper())
        for n, news_type, place in ANSWER.findall(answer.lower())
        if news_type in NEWS_TYPES and 1 <= int(n) <= n_titles
    }


class SpendCapReached(RuntimeError):
    pass


class HeadlineClassifier:
    """Asks the model about headlines, and stops before a run could spend more than
    ``max_usd``."""

    def __init__(
        self,
        model: Model = MODELS[DEFAULT_MODEL],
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
                config=Config(retries={"max_attempts": 4, "mode": "adaptive"}, read_timeout=300),
            )
        self.model, self.client, self.max_usd, self.workers = model, client, max_usd, workers
        self.usd = 0.0
        self.calls = 0
        self.errors = 0
        self.capped = False
        self._lock = threading.Lock()

    def cost(self, tokens_in: int, tokens_out: int) -> float:
        return (tokens_in * self.model.usd_in + tokens_out * self.model.usd_out) / 1e6

    def ask(self, titles: list[str]) -> dict[int, tuple[str, str | None]]:
        text = "\n".join(f"{n}: {t}" for n, t in enumerate(titles, 1))
        max_out = 20 * len(titles) + (4000 if self.model.reasoning else 0)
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
        if self.model.flex:
            request["serviceTier"] = {"type": "flex"}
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

    def classify(self, rows: list[tuple[str, str]]) -> dict[str, tuple[str, str | None]]:
        """rows: (story_key, title). Returns story_key → (type, place) for every headline
        the model answered. A failed call is logged and its headlines wait for the next
        run."""
        got: dict[str, tuple[str, str | None]] = {}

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


Label = tuple[str, str, str, str | None]  # story_key, title, news_type, place


def labels_table(rows: list[Label], model_id: str, ingested_at: datetime) -> pa.Table:
    """Text columns, as in the rest of bronze, plus the time the labels were written."""
    columns = {
        "story_key": [r[0] for r in rows],
        "title": [r[1] for r in rows],
        "news_type": [r[2] for r in rows],
        "place": [r[3] for r in rows],
        "model": [model_id] * len(rows),
    }
    schema = pa.schema(
        [(name, pa.string()) for name in COLUMNS] + [(INGESTED_AT, pa.timestamp("us", tz="UTC"))]
    )
    return pa.table({**columns, INGESTED_AT: [ingested_at] * len(rows)}, schema=schema)


def write_labels(lake: Lake, rows: list[Label], model_id: str, now: datetime) -> str | None:
    """Write one run's labels; returns the file's location, or None if there are none."""
    if not rows:
        return None
    key = f"bronze/{TABLE}/date={now:%Y-%m-%d}/{now:%Y%m%d%H%M%S}.parquet"
    lake.write_parquet(labels_table(rows, model_id, now), key)
    return lake.location(key)


def classify_pending(
    pending: list[tuple[str, str]],
    lake: Lake,
    classifier: HeadlineClassifier,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Label the pending stories (story_key, title) and write the answers to the lake."""
    now = now or datetime.now(UTC)
    labels = classifier.classify(pending)
    titles = dict(pending)
    rows = [(key, titles[key], news_type, place) for key, (news_type, place) in labels.items()]
    location = write_labels(lake, rows, classifier.model.model_id, now)
    summary = {
        "pending": len(pending),
        "labelled": len(labels),
        "calls": classifier.calls,
        "failed_calls": classifier.errors,
        "spend_capped": classifier.capped,
        "usd": round(classifier.usd, 4),
        "file": location,
    }
    log.info("Headline labels: %s", summary)
    return summary


def load_file(path: Path, lake: Lake, *, now: datetime | None = None) -> str | None:
    """Labels from a CSV (story_key, title, news_type, place) into the lake: test fixtures.
    An empty place is none."""
    with path.open(newline="") as f:
        rows = [
            (r["story_key"], r["title"], r["news_type"], r["place"] or None)
            for r in csv.DictReader(f)
        ]
    return write_labels(lake, rows, "fixture", now or datetime.now(UTC))
