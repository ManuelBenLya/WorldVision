"""The chat's example questions, answered once a week, on Mondays (ADR-0014 amendment).

A visitor opens them without spending a question: the function answers them after the
daily build and writes ``serving/ask/examples.json``, which CloudFront serves next to the
manifest. A visitor's follow-up to an example continues from its stored answer.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ask.bedrock import ANSWER_MODEL_NAME, Bedrock, ChatModel
from ask.chat import ask
from ask.index import StoryIndex
from ask.turns import turn_json
from ingestion.lake import Lake

log = logging.getLogger(__name__)

EXAMPLES_KEY = "serving/ask/examples.json"
CHECK_EVERY_SECONDS = 300.0


@dataclass(frozen=True)
class Example:
    example_id: str
    question: str


# In three languages: the chat answers in the question's.
EXAMPLES: tuple[Example, ...] = (
    Example("world", "What were the most important stories of the last day?"),
    Example("spain", "¿Qué ha pasado en España estos días?"),
    Example("protests", "Where have there been protests this week?"),
    Example("economy", "What is happening in the world economy?"),
    Example("africa", "Quoi de neuf en Afrique cette semaine ?"),
)


def answer_examples(
    bedrock: Bedrock, model: ChatModel, index: StoryIndex, data_until: str | None
) -> dict[str, Any]:
    """Every example answered from the same stories, in parallel. One that fails is left
    out: yesterday's set is not kept, its stories may have left the map."""

    def one(example: Example) -> dict[str, Any] | None:
        try:
            result = ask(bedrock, model, index, [], example.question)
        except Exception:
            log.exception("Example %s failed", example.example_id)
            return None
        return {"id": example.example_id, "turn": turn_json(result)}

    with ThreadPoolExecutor(len(EXAMPLES)) as pool:
        answered = [a for a in pool.map(one, EXAMPLES) if a is not None]
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "data_until_utc": data_until,
        "model": ANSWER_MODEL_NAME,
        "examples": answered,
    }


def write_examples(lake: Lake, examples: dict[str, Any]) -> None:
    lake.write_bytes(
        json.dumps(examples, ensure_ascii=False).encode(),
        EXAMPLES_KEY,
        content_type="application/json",
    )


class ExampleSource:
    """The stored examples, for a follow-up to one of them; read again every few
    minutes."""

    def __init__(
        self,
        lake: Lake,
        *,
        check_every: float = CHECK_EVERY_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.lake, self.check_every, self.clock = lake, check_every, clock
        self._turns: dict[str, dict[str, Any]] = {}
        self._checked = float("-inf")
        self._lock = threading.Lock()

    def turn(self, example_id: str) -> dict[str, Any] | None:
        with self._lock:
            if self.clock() - self._checked >= self.check_every:
                try:
                    stored = json.loads(self.lake.read_bytes(EXAMPLES_KEY))
                    self._turns = {e["id"]: e["turn"] for e in stored["examples"]}
                except FileNotFoundError:
                    self._turns = {}
                self._checked = self.clock()
            return self._turns.get(example_id)
