"""The summarizer of the experiment in ADR-0013, which rejected the summaries: an LLM
writes a short summary of a top country's week from the map's headlines, every sentence
citing its stories.

- ``group_inputs`` turns the rows of the dbt analysis ``country_summary_inputs`` (the
  best stories of the country's week in two parts: conflict and protests, and the rest)
  into numbered stories.
- ``Summarizer`` asks the model for one country at a time: 1 to 3 sentences on conflict and
  protests, 1 or 2 on the other news, each citing stories by number (prompt: ``PROMPT.md``).
  ``check`` refuses an answer that breaks the format, cites a story that was not given or
  one of the other part, cites more than three stories in a sentence or leaves a sentence
  uncited; such a country is asked once more, then left without a summary.

The model reads headlines only, never the articles. The measurement is in
``validation/summaries/__main__.py``; ``tests/test_summaries.py`` pins the prompt's
fingerprint, the prompt the measurement of ADR-0013 used.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from enrichment.headlines import DEFAULT_MODEL, MODELS, REGION, Model, SpendCapReached

log = logging.getLogger(__name__)

PARTS = ("conflict_protest", "other")
PART_TITLES = {"conflict_protest": "Conflict and protest stories", "other": "Other stories"}
MAX_SENTENCES = {"conflict_protest": 3, "other": 2}
MAX_WORDS = 45  # the prompt asks for 35: a little slack before an answer is refused
MAX_CITES = 3  # stories per sentence: more, and facts drift to the wrong actor
WORKERS = 4

INSTRUCTIONS = Path(__file__).with_name("PROMPT.md").read_text()

# The columns of the analysis country_summary_inputs the summarizer reads, in order.
INPUT_COLUMNS = (
    "country_iso3",
    "country_name",
    "index_day",
    "part",
    "story_rank",
    "story_id",
    "news_type_name",
    "n_headlines",
    "source_name",
    "source_url",
    "first_seen",
    "headline_rank",
    "title",
)


@dataclass
class Story:
    number: int  # the story's number in the prompt
    story_id: str
    part: str
    type_name: str
    n_headlines: int
    day: str  # YYYY-MM-DD, when it first appeared
    source_name: str | None
    source_url: str | None
    headlines: list[str] = field(default_factory=list)


@dataclass
class Country:
    country_iso3: str
    country_name: str
    index_day: str  # YYYY-MM-DD
    stories: list[Story] = field(default_factory=list)

    def part(self, name: str) -> list[Story]:
        return [s for s in self.stories if s.part == name]


def group_inputs(rows: Iterable[Sequence[str | None]]) -> list[Country]:
    """Rows of INPUT_COLUMNS (as text, ordered by country, part, story, headline) into
    countries. Stories are numbered from 1 across both parts, conflict and protests first."""
    countries: dict[str, Country] = {}
    stories: dict[tuple[str, str], Story] = {}
    for row in rows:
        r = dict(zip(INPUT_COLUMNS, row, strict=True))
        iso3 = str(r["country_iso3"])
        country = countries.get(iso3)
        if country is None:
            country = countries[iso3] = Country(
                iso3, str(r["country_name"]), str(r["index_day"])[:10]
            )
        story = stories.get((iso3, str(r["story_id"])))
        if story is None:
            story = stories[(iso3, str(r["story_id"]))] = Story(
                number=0,
                story_id=str(r["story_id"]),
                part=str(r["part"]),
                type_name=str(r["news_type_name"]),
                n_headlines=int(float(r["n_headlines"] or 1)),
                day=str(r["first_seen"])[:10],
                source_name=r["source_name"],
                source_url=r["source_url"],
            )
            country.stories.append(story)
        if r["title"] and r["title"] not in story.headlines:
            story.headlines.append(str(r["title"]))
    for country in countries.values():
        country.stories.sort(key=lambda s: PARTS.index(s.part))
        for number, story in enumerate(country.stories, 1):
            story.number = number
    return list(countries.values())


def _day(value: str) -> str:
    return f"{date.fromisoformat(value):%-d %b}"


def prompt_text(country: Country) -> str:
    """The user message: the country, the week and the numbered stories of each part."""
    last = date.fromisoformat(country.index_day)
    lines = [
        f"Country: {country.country_name}",
        f"Week: {last - timedelta(days=6):%-d %b} to {last:%-d %b %Y}",
    ]
    for part in PARTS:
        lines += ["", f"{PART_TITLES[part]} ({part}):"]
        stories = country.part(part)
        if not stories:
            lines.append("none")
        for s in stories:
            told = "1 headline" if s.n_headlines == 1 else f"{s.n_headlines} headlines"
            lines.append(f"[{s.number}] {_day(s.day)} · {told} · {s.type_name}")
            lines.append(f'    "{s.headlines[0]}"')
            if len(s.headlines) > 1:
                lines.append("    also: " + "; ".join(f'"{h}"' for h in s.headlines[1:]))
    return "\n".join(lines)


class InvalidSummary(ValueError):
    pass


@dataclass(frozen=True)
class Sentence:
    text: str
    cites: tuple[int, ...]


CITATION_MARK = re.compile(r"\[\s*\d+(\s*,\s*\d+)*\s*\]")


def parse_answer(answer: str) -> dict[str, Any]:
    """The JSON object in the model's answer (code fences and stray text around it are
    tolerated)."""
    start, end = answer.find("{"), answer.rfind("}")
    if start < 0 or end < start:
        raise InvalidSummary("the answer has no JSON object")
    try:
        parsed = json.loads(answer[start : end + 1])
    except json.JSONDecodeError as exc:
        raise InvalidSummary(f"the answer is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise InvalidSummary("the answer is not a JSON object")
    return parsed


def check(parsed: dict[str, Any], country: Country) -> dict[str, list[Sentence]]:
    """The sentences of each part, or InvalidSummary with what is wrong: a part missing or
    with too many sentences, a sentence without citations, a citation of a story that was
    not given or belongs to the other part, citation marks left in the text, a sentence
    far too long."""
    out: dict[str, list[Sentence]] = {}
    for part in PARTS:
        items = parsed.get(part)
        if not isinstance(items, list):
            raise InvalidSummary(f"`{part}` must be a list")
        numbers = {s.number for s in country.part(part)}
        if not numbers and items:
            raise InvalidSummary(f"`{part}` has no stories, so it must be an empty list")
        if numbers and not items:
            raise InvalidSummary(f"`{part}` needs at least one sentence")
        if len(items) > MAX_SENTENCES[part]:
            raise InvalidSummary(f"`{part}` has more than {MAX_SENTENCES[part]} sentences")
        sentences = []
        for item in items:
            if not isinstance(item, dict):
                raise InvalidSummary(f"each sentence of `{part}` must be an object")
            text, cites = item.get("text"), item.get("cites")
            if not isinstance(text, str) or not text.strip():
                raise InvalidSummary(f"a sentence of `{part}` has no text")
            if CITATION_MARK.search(text):
                raise InvalidSummary("citation numbers go in `cites`, not in the text")
            if len(text.split()) > MAX_WORDS:
                raise InvalidSummary(f"a sentence of `{part}` is longer than 35 words")
            if not isinstance(cites, list) or not cites:
                raise InvalidSummary(f"every sentence must cite stories: {text!r}")
            if not all(isinstance(c, int) and not isinstance(c, bool) for c in cites):
                raise InvalidSummary("`cites` must be a list of story numbers")
            if len(set(cites)) > MAX_CITES:
                raise InvalidSummary(f"a sentence cites more than {MAX_CITES} stories: split it")
            wrong = sorted(set(cites) - numbers)
            if wrong:
                raise InvalidSummary(
                    f"stories {wrong} are not stories of `{part}`: cite only its own"
                )
            sentences.append(Sentence(text.strip(), tuple(dict.fromkeys(cites))))
        out[part] = sentences
    return out


@dataclass
class Summary:
    country: Country
    parts: dict[str, list[Sentence]]


class Summarizer:
    """Asks the model for each country's summary, and stops before a run could spend more
    than ``max_usd``."""

    def __init__(
        self,
        model: Model = MODELS[DEFAULT_MODEL],
        *,
        max_usd: float,
        client: Any = None,
        reasoning_effort: str = "medium",
    ) -> None:
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "bedrock-runtime",
                region_name=REGION,
                config=Config(retries={"max_attempts": 4, "mode": "adaptive"}, read_timeout=300),
            )
        self.model, self.client, self.max_usd = model, client, max_usd
        self.reasoning_effort = reasoning_effort
        self.usd = 0.0
        self.calls = 0
        self.errors = 0
        self.retries = 0
        self.capped = False
        self._lock = threading.Lock()

    def cost(self, tokens_in: int, tokens_out: int) -> float:
        return (tokens_in * self.model.usd_in + tokens_out * self.model.usd_out) / 1e6

    def ask(self, messages: list[dict[str, Any]]) -> str:
        max_out = 1500 + (6000 if self.model.reasoning else 0)
        chars = len(INSTRUCTIONS) + sum(len(c["text"]) for m in messages for c in m["content"])
        # The worst case is reserved before the call, so concurrent calls cannot overshoot
        # the cap together (as in enrichment/headlines.py).
        worst = self.cost(chars // 2, max_out)
        with self._lock:
            if self.usd + worst > self.max_usd:
                self.capped = True
                raise SpendCapReached(f"${self.usd:.4f} spent, cap ${self.max_usd:.2f}")
            self.usd += worst
        request: dict[str, Any] = {
            "modelId": self.model.model_id,
            "system": [{"text": INSTRUCTIONS}],
            "messages": messages,
            "inferenceConfig": {"maxTokens": max_out, "temperature": 0},
        }
        if self.model.reasoning:
            request["additionalModelRequestFields"] = {"reasoning_effort": self.reasoning_effort}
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
        return "\n".join(
            block["text"] for block in response["output"]["message"]["content"] if "text" in block
        )

    def summarize(self, country: Country) -> Summary:
        """The country's summary; InvalidSummary if the second answer still breaks the
        rules. The first answer's fault is sent back with the retry."""
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": [{"text": prompt_text(country)}]}
        ]
        answer = self.ask(messages)
        try:
            return Summary(country, check(parse_answer(answer), country))
        except InvalidSummary as fault:
            with self._lock:
                self.retries += 1
            messages += [
                {"role": "assistant", "content": [{"text": answer}]},
                {
                    "role": "user",
                    "content": [
                        {"text": f"{fault}. Answer again, JSON only, following every rule."}
                    ],
                },
            ]
        answer = self.ask(messages)
        return Summary(country, check(parse_answer(answer), country))

    def summarize_all(self, countries: list[Country]) -> list[Summary]:
        """Every country the model answered well. A failed or refused country is logged and
        left out."""
        done: list[Summary] = []

        def run(country: Country) -> None:
            try:
                summary = self.summarize(country)
            except SpendCapReached:
                return
            except Exception as exc:  # throttling, timeouts, an answer refused twice
                with self._lock:
                    self.errors += 1
                log.warning("No summary for %s: %s", country.country_iso3, exc)
                return
            with self._lock:
                done.append(summary)

        with ThreadPoolExecutor(WORKERS) as pool:
            list(pool.map(run, countries))
        order = {c.country_iso3: i for i, c in enumerate(countries)}
        return sorted(done, key=lambda s: order[s.country.country_iso3])
