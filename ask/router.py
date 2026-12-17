"""The router: an LLM turns the visitor's question into a search of the stories."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ask.bedrock import ROUTER, Bedrock
from ask.index import WINDOW_DAYS, Query, Story, StoryIndex

NEWS_TYPES = (
    "conflict",
    "protest",
    "cooperation",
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
)
KINDS = ("news", "out_of_window", "off_topic")
MAX_TOKENS = 2000

_TEMPLATE = Path(__file__).with_name("ROUTER.md").read_text()


@dataclass(frozen=True)
class Turn:
    """An earlier question and the stories its answer cited, in the answer's order."""

    question: str
    stories: tuple[Story, ...] = ()


@dataclass(frozen=True)
class Route:
    language: str
    kind: str
    query: Query
    refs: tuple[int, ...] = ()
    raw: dict[str, Any] = field(default_factory=dict, compare=False)


def instructions(index: StoryIndex) -> str:
    return _TEMPLATE.replace("{continents}", ", ".join(sorted(index.continents))).replace(
        "{news_types}", ", ".join(NEWS_TYPES)
    )


def _day(value) -> str:
    return f"{value:%-d %b %Y}"


def prompt_text(index: StoryIndex, history: list[Turn], question: str) -> str:
    lines = [
        f"The news covers {_day(index.day(WINDOW_DAYS - 1))} to {_day(index.last_day)} "
        f"(day 0 is {_day(index.last_day)}).",
    ]
    if history:
        lines.append("")
        lines.append("Conversation so far:")
        for turn in history:
            lines.append(f"Q: {turn.question}")
            for n, story in enumerate(turn.stories, 1):
                lines.append(f"  [{n}] {story.title}")
    lines += ["", f"Latest question: {question}"]
    return "\n".join(lines)


def parse(text: str) -> dict[str, Any]:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("the router's answer has no JSON object")
    return json.loads(text[start : end + 1])


def _codes(values: Any, allowed: frozenset[str] | tuple[str, ...]) -> tuple[str, ...]:
    if not isinstance(values, list):
        return ()
    return tuple(dict.fromkeys(str(v) for v in values if str(v) in allowed))


def _days(value: Any, default: int) -> int:
    try:
        return min(max(int(value), 0), WINDOW_DAYS - 1)
    except (TypeError, ValueError):
        return default


def to_route(raw: dict[str, Any], index: StoryIndex, history: list[Turn]) -> Route:
    """The router's answer, kept within what the index knows: unknown countries, regions
    and types are dropped, days are clamped to the window."""
    kind = raw.get("kind") if raw.get("kind") in KINDS else "news"
    days_from = _days(raw.get("days_from"), WINDOW_DAYS - 1)
    days_to = _days(raw.get("days_to"), 0)
    if days_to > days_from:
        days_from, days_to = days_to, days_from
    search = raw.get("search")
    search = search.strip()[:200] if isinstance(search, str) and search.strip() else None
    earlier = len(history[-1].stories) if history else 0
    refs = tuple(
        dict.fromkeys(
            r
            for r in raw.get("refs") or []
            if isinstance(r, int) and not isinstance(r, bool) and 1 <= r <= earlier
        )
    )
    language = raw.get("language")
    return Route(
        language=language.strip() if isinstance(language, str) and language.strip() else "English",
        kind=kind,
        query=Query(
            countries=_codes(raw.get("countries"), index.countries),
            continents=_codes(raw.get("continents"), index.continents),
            news_types=_codes(raw.get("news_types"), NEWS_TYPES),
            days_from=days_from,
            days_to=days_to,
            search=search,
        ),
        refs=refs,
        raw=raw,
    )


def route(bedrock: Bedrock, index: StoryIndex, history: list[Turn], question: str) -> Route:
    reply = bedrock.converse(
        ROUTER,
        instructions(index),
        [{"role": "user", "content": [{"text": prompt_text(index, history, question)}]}],
        MAX_TOKENS,
    )
    return to_route(parse(reply.text), index, history)
