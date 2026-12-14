"""Map stories about the same event, grouped by what their headlines say (ADR-0012).

The map groups syndicated articles by their normalized headline (``story_key``), so every
outlet that writes its own headline about an event adds a story, and a point, of its own:
in December 2026 about one point in six repeated an event already on the map. Here each
headline becomes a vector, and stories whose headlines say the same thing share a group,
which the map draws as one point.

- The transformation lists the stories that have a headline and no group yet
  (``int_map__group_pending``), newest first.
- Titan Text Embeddings v2 on Bedrock turns each headline into a vector (``Embedder``).
- ``assign_groups`` takes the stories in the order they appeared. Each one joins the group
  of the most similar story seen within ``WINDOW`` when the two headlines are at least
  ``SIMILARITY`` alike and the story is at least ``FOUNDER_SIMILARITY`` alike to the
  group's first story. That anchor keeps a chain of similar headlines from drifting to
  another event, and ends a group ``WINDOW`` after its first story. Otherwise the story
  starts a group of its own, keyed by its own ``story_key``.
- ``group_pending`` writes the answers to the lake as
  ``bronze/story_groups/date=<day>/<time>.parquet``, vectors included: later runs compare
  their new stories with them. Each story is grouped once and its group is kept.
- dbt draws each group as one map story (``int_map__story_groups``) and lists its other
  headlines in the story's panel.

The thresholds were measured on headline pairs labelled blind
(``validation/story_groups.py``): changing them, the model or the vector size voids that
measurement.
"""

from __future__ import annotations

import csv
import json
import logging
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from ingestion.lake import Lake

log = logging.getLogger(__name__)

TABLE = "story_groups"
COLUMNS = ("story_key", "title", "group_key", "similarity", "first_seen", "model")
EMBEDDING = "embedding"
INGESTED_AT = "_ingested_at"

REGION = "eu-west-1"
MODEL_ID = "amazon.titan-embed-text-v2:0"
DIMENSIONS = 512
USD_PER_MILLION_TOKENS = 0.02  # eu-west-1, 2026-12
# The account's on-demand quota for the model is 600 requests a minute.
REQUESTS_PER_SECOND = 9.0
# Failed calls after which a run stops asking: Bedrock is down or the role cannot call it.
MAX_ERRORS = 20

SIMILARITY = 0.60
FOUNDER_SIMILARITY = 0.45
WINDOW = timedelta(hours=48)
# Days of files a run reads to compare with: a story seen within WINDOW was written on
# one of them (files are dated by the day they were written).
LOOKBACK_DAYS = 3

# The stories that need a group, newest first (schema: "<prefix>intermediate").
PENDING_SQL = """select story_key, title, first_seen
from {schema}.int_map__group_pending
order by first_seen desc, story_key
limit {limit}"""


def parse_time(value: datetime | str) -> datetime:
    """A timestamp from DuckDB (a datetime) or Athena (text: 2026-12-14 10:15:00.000 UTC)."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value.strip().removesuffix(" UTC").replace(" ", "T"))
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class SpendCapReached(RuntimeError):
    pass


class Embedder:
    """Titan Text Embeddings v2 on Bedrock, kept under the account's request quota, and
    stopped before a run could spend more than ``max_usd``."""

    def __init__(
        self,
        *,
        max_usd: float,
        client: Any = None,
        workers: int = 6,
        requests_per_second: float = REQUESTS_PER_SECOND,
    ) -> None:
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "bedrock-runtime",
                region_name=REGION,
                config=Config(retries={"max_attempts": 6, "mode": "adaptive"}),
            )
        self.client, self.max_usd, self.workers = client, max_usd, workers
        self.interval = 1 / requests_per_second if requests_per_second else 0.0
        self.usd = 0.0
        self.calls = 0
        self.errors = 0
        self.capped = False
        self._lock = threading.Lock()
        self._next_call = time.monotonic()

    @property
    def stopped(self) -> bool:
        return self.capped or self.errors >= MAX_ERRORS

    def _wait_turn(self) -> None:
        """Space the calls of every thread ``interval`` seconds apart."""
        with self._lock:
            now = time.monotonic()
            start = max(self._next_call, now)
            self._next_call = start + self.interval
        if start > now:
            time.sleep(start - now)

    def embed_one(self, text: str) -> np.ndarray:
        # The worst case, a token per character, is reserved before the call, so
        # concurrent calls cannot overshoot the cap together.
        worst = len(text) * USD_PER_MILLION_TOKENS / 1e6
        with self._lock:
            if self.usd + worst > self.max_usd:
                self.capped = True
                raise SpendCapReached(f"${self.usd:.4f} spent, cap ${self.max_usd:.2f}")
            self.usd += worst
        self._wait_turn()
        try:
            response = self.client.invoke_model(
                modelId=MODEL_ID,
                body=json.dumps({"inputText": text, "dimensions": DIMENSIONS, "normalize": True}),
            )
            body = json.loads(response["body"].read())
        except Exception:
            with self._lock:
                self.usd -= worst
            raise
        with self._lock:
            self.usd += body["inputTextTokenCount"] * USD_PER_MILLION_TOKENS / 1e6 - worst
            self.calls += 1
        return np.asarray(body["embedding"], dtype=np.float32)

    def embed(self, titles: Sequence[str]) -> list[np.ndarray | None]:
        """A unit vector per title; None where the call failed or the run stopped asking.
        Those stories wait for the next run."""

        def run(text: str) -> np.ndarray | None:
            if self.stopped or not text.strip():
                return None
            try:
                return self.embed_one(text)
            except SpendCapReached:
                return None
            except Exception as exc:  # throttling past the retries, timeouts, an outage
                with self._lock:
                    self.errors += 1
                log.warning("Embedding a headline failed: %s", exc)
                return None

        with ThreadPoolExecutor(self.workers) as pool:
            return list(pool.map(run, titles))


@dataclass(frozen=True)
class Grouped:
    """Stories grouped by earlier runs: what new stories are compared with."""

    keys: list[str]
    groups: list[str]
    times: np.ndarray  # first seen, in epoch seconds
    vectors: np.ndarray  # (stories, DIMENSIONS), unit length

    @classmethod
    def empty(cls) -> Grouped:
        return cls([], [], np.empty(0), np.empty((0, DIMENSIONS), np.float32))


Assignment = tuple[str, str, float | None]  # story_key, group_key, similarity


def assign_groups(
    new: Sequence[tuple[str, datetime, np.ndarray]], known: Grouped
) -> list[Assignment]:
    """Group new stories (story_key, first seen, vector), in the order they appeared.

    Each one joins the group of its most similar story seen within ``WINDOW``, known or
    new, when the similarity is at least ``SIMILARITY`` and the group's first story is
    also within ``WINDOW`` and at least ``FOUNDER_SIMILARITY`` alike; otherwise it starts
    its own group. Returns, in that order, the story, its group and the similarity of the
    story it joined (None when it starts a group).
    """
    # The stories of this run go to arrays of their own: the known vectors, the bulk of
    # the memory, are compared with in place rather than copied.
    fresh = np.empty((len(new), DIMENSIONS), np.float32)
    fresh_times = np.empty(len(new))
    groups = list(known.groups)
    row_of = {key: row for row, key in enumerate(known.keys)}
    window = WINDOW.total_seconds()
    size = len(known.keys)

    def vector_at(row: int) -> np.ndarray:
        return known.vectors[row] if row < len(known.keys) else fresh[row - len(known.keys)]

    def time_at(row: int) -> float:
        return known.times[row] if row < len(known.keys) else fresh_times[row - len(known.keys)]

    assigned: list[Assignment] = []
    for done, (story_key, first_seen, vector) in enumerate(
        sorted(new, key=lambda story: (story[1], story[0]))
    ):
        seen = first_seen.timestamp()
        group, similarity = story_key, None
        if size:
            similar = np.concatenate((known.vectors @ vector, fresh[:done] @ vector))
            all_times = np.concatenate((known.times, fresh_times[:done]))
            similar[np.abs(all_times - seen) > window] = -1.0
            nearest = int(np.argmax(similar))
            founder = row_of.get(groups[nearest])
            if (
                similar[nearest] >= SIMILARITY
                and founder is not None
                and abs(time_at(founder) - seen) <= window
                and float(vector_at(founder) @ vector) >= FOUNDER_SIMILARITY
            ):
                group, similarity = groups[nearest], float(similar[nearest])
        fresh[done], fresh_times[done] = vector, seen
        groups.append(group)
        row_of.setdefault(story_key, size)
        size += 1
        assigned.append((story_key, group, similarity))
    return assigned


def as_text(moment: datetime) -> str:
    """first_seen as bronze keeps it: UTC to the second, so text order is time order."""
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def load_grouped(lake: Lake, now: datetime, since: datetime, until: datetime) -> Grouped:
    """The stories grouped in the files of the last ``LOOKBACK_DAYS`` days that first
    appeared between ``since`` and ``until``, with their vectors. A story written twice
    keeps its first group, as in dbt.

    Two passes keep the memory to the vectors the run compares with, even while a backlog
    fills the recent files: the first reads only keys and times, to size the matrix; the
    second copies the wanted vectors into it a file at a time.
    """
    prefix = f"bronze/{TABLE}"
    first_day = (now - timedelta(days=LOOKBACK_DAYS - 1)).date().isoformat()
    files = [
        f"{prefix}/{folder}/{name}"
        for folder in lake.list_dirs(prefix)
        if folder.startswith("date=") and folder.removeprefix("date=") >= first_day
        for name in sorted(lake.list_names(f"{prefix}/{folder}"))
        if name.endswith(".parquet")
    ]

    loaded: set[str] = set()
    wanted: dict[str, list[int]] = {}
    for file in files:
        table = lake.read_parquet(file, ["story_key", "first_seen"])
        in_time = pc.and_(
            pc.greater_equal(table["first_seen"], as_text(since)),
            pc.less_equal(table["first_seen"], as_text(until)),
        )
        flags = pc.fill_null(in_time, False).to_pylist()
        rows = []
        # The first copy of a story wins, whether or not the run wants it.
        for row, key in enumerate(table["story_key"].to_pylist()):
            if key not in loaded:
                loaded.add(key)
                if flags[row]:
                    rows.append(row)
        if rows:
            wanted[file] = rows
    if not wanted:
        return Grouped.empty()

    vectors = np.empty((sum(map(len, wanted.values())), DIMENSIONS), np.float32)
    keys: list[str] = []
    groups: list[str] = []
    times: list[float] = []
    for file, rows in wanted.items():
        columns = ["story_key", "group_key", "first_seen", EMBEDDING]
        table = lake.read_parquet(file, columns).take(rows)
        # Test fixtures carry no vectors.
        table = table.filter(pc.equal(pc.list_value_length(table[EMBEDDING]), DIMENSIONS))
        start = len(keys)
        flat = pc.list_flatten(table[EMBEDDING]).to_numpy()
        vectors[start : start + table.num_rows] = flat.reshape(-1, DIMENSIONS)
        keys += table["story_key"].to_pylist()
        groups += table["group_key"].to_pylist()
        times += [parse_time(seen).timestamp() for seen in table["first_seen"].to_pylist()]
        # Arrow's allocator keeps freed buffers for reuse; a backlog's files would add up.
        del table, flat
        pa.default_memory_pool().release_unused()
    if not keys:
        return Grouped.empty()
    return Grouped(keys, groups, np.array(times), vectors[: len(keys)])


Row = tuple[str, str, str, float | None, datetime, np.ndarray | None]
# story_key, title, group_key, similarity, first_seen, vector


def groups_table(rows: Sequence[Row], model_id: str, ingested_at: datetime) -> pa.Table:
    """Text columns, as in the rest of bronze, plus the vector and when it was written."""
    columns = {
        "story_key": [r[0] for r in rows],
        "title": [r[1] for r in rows],
        "group_key": [r[2] for r in rows],
        "similarity": [None if r[3] is None else f"{r[3]:.4f}" for r in rows],
        "first_seen": [as_text(r[4]) for r in rows],
        "model": [model_id] * len(rows),
        EMBEDDING: [None if r[5] is None else r[5].tolist() for r in rows],
        INGESTED_AT: [ingested_at] * len(rows),
    }
    schema = pa.schema(
        [(name, pa.string()) for name in COLUMNS]
        + [(EMBEDDING, pa.list_(pa.float32())), (INGESTED_AT, pa.timestamp("us", tz="UTC"))]
    )
    return pa.table(columns, schema=schema)


def write_groups(lake: Lake, rows: Sequence[Row], model_id: str, now: datetime) -> str | None:
    """Write one run's groups; returns the file's location, or None if there are none."""
    if not rows:
        return None
    key = f"bronze/{TABLE}/date={now:%Y-%m-%d}/{now:%Y%m%d%H%M%S}.parquet"
    lake.write_parquet(groups_table(rows, model_id, now), key)
    return lake.location(key)


def group_pending(
    pending: Sequence[tuple[str, str, datetime | str]],
    lake: Lake,
    embedder: Embedder,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Group the pending stories (story_key, title, first seen) and write them to the lake."""
    now = now or datetime.now(UTC)
    seen = [parse_time(first_seen) for _, _, first_seen in pending]
    known = (
        load_grouped(lake, now, min(seen) - WINDOW, max(seen) + WINDOW)
        if pending
        else Grouped.empty()
    )
    vectors = embedder.embed([title for _, title, _ in pending])
    stories = {
        key: (title, parse_time(first_seen), vector)
        for (key, title, first_seen), vector in zip(pending, vectors, strict=True)
        if vector is not None
    }
    assigned = assign_groups(
        [(key, seen, vector) for key, (_, seen, vector) in stories.items()], known
    )
    rows = [
        (key, stories[key][0], group, similarity, stories[key][1], stories[key][2])
        for key, group, similarity in assigned
    ]
    summary = {
        "pending": len(pending),
        "grouped": len(rows),
        "joined": sum(1 for row in rows if row[3] is not None),
        "compared_with": len(known.keys),
        "calls": embedder.calls,
        "failed_calls": embedder.errors,
        "spend_capped": embedder.capped,
        "usd": round(embedder.usd, 5),
        "file": write_groups(lake, rows, MODEL_ID, now),
    }
    log.info("Story groups: %s", summary)
    return summary


def load_file(path: Path, lake: Lake, *, now: datetime | None = None) -> str | None:
    """Groups from a CSV (story_key, title, group_key, similarity, first_seen) into the
    lake, without vectors: test fixtures. An empty similarity starts a group."""
    with path.open(newline="") as f:
        rows = [
            (
                r["story_key"],
                r["title"],
                r["group_key"],
                float(r["similarity"]) if r["similarity"] else None,
                parse_time(r["first_seen"]),
                None,
            )
            for r in csv.DictReader(f)
        ]
    return write_groups(lake, rows, "fixture", now or datetime.now(UTC))
