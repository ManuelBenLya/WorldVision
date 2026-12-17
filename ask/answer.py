"""The answer: the answering LLM writes one point per story, each citing it."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ask.bedrock import Bedrock, ChatModel
from ask.index import WINDOW_DAYS, Story, StoryIndex
from ask.router import Turn

INSTRUCTIONS = Path(__file__).with_name("ANSWER.md").read_text()
MAX_POINTS = 6
MAX_WORDS = 45  # the prompt asks for 35: a little slack before an answer is refused
MAX_INTRO_WORDS = 30
# The note is the one free text of an answer. Added after the model test, in which no note
# of the chosen model passed 44 words: it keeps a public answer from turning into an essay.
MAX_NOTE_WORDS = 60
MAX_TOKENS = 1500
REASONING_TOKENS = 6000  # room for the models that think before answering

CITATION_MARK = re.compile(r"\[\s*\d+(\s*,\s*\d+)*\s*\]")


class InvalidAnswer(ValueError):
    pass


@dataclass(frozen=True)
class Point:
    text: str
    story: int  # the story's number in the prompt


@dataclass(frozen=True)
class Answer:
    intro: str
    points: tuple[Point, ...]
    note: str

    def to_json(self, stories: list[Story]) -> dict[str, Any]:
        return {
            "intro": self.intro,
            "points": [
                {"text": p.text, "story_id": stories[p.story - 1].story_id} for p in self.points
            ],
            "note": self.note,
        }


def _day(value) -> str:
    return f"{value:%-d %b}"


def prompt_text(
    index: StoryIndex,
    history: list[tuple[Turn, Answer]],
    question: str,
    stories: list[Story],
) -> str:
    lines = [
        f"The news covers {_day(index.day(WINDOW_DAYS - 1))} to "
        f"{index.last_day:%-d %b %Y}; the last day may be incomplete.",
    ]
    if history:
        lines += ["", "Conversation so far:"]
        for turn, answer in history:
            lines.append(f"Q: {turn.question}")
            if answer.intro:
                lines.append(f"A: {answer.intro}")
            for n, point in enumerate(answer.points, 1):
                lines.append(f"  {n}. {point.text}")
            if answer.note:
                lines.append(f"  ({answer.note})")
    lines += ["", f"Question: {question}", "", "Stories:"]
    if not stories:
        lines.append("none: no story fits the question.")
    for n, s in enumerate(stories, 1):
        told = "1 headline" if s.n_headlines == 1 else f"{s.n_headlines} headlines"
        place = s.country_name or "no country"
        lines.append(f"[{n}] {_day(s.first_seen)} · {place} · {s.news_type_name} · {told}")
        lines.append(f'    "{s.title}"')
        if s.other_titles:
            lines.append("    also: " + "; ".join(f'"{h}"' for h in s.other_titles))
    return "\n".join(lines)


def parse(text: str) -> dict[str, Any]:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise InvalidAnswer("the answer has no JSON object")
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise InvalidAnswer(f"the answer is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise InvalidAnswer("the answer is not a JSON object")
    return parsed


def _text(value: Any, name: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise InvalidAnswer(f"`{name}` must be a string")
    if CITATION_MARK.search(value):
        raise InvalidAnswer("story numbers go in `story`, not in the text")
    return value.strip()


def check(parsed: dict[str, Any], n_stories: int) -> Answer:
    """The answer, or InvalidAnswer with what is wrong: points that cite no story or one
    that was not given, too many or too long points, citation marks in the text, or an
    answer with neither points nor a note."""
    intro = _text(parsed.get("intro"), "intro")
    note = _text(parsed.get("note"), "note")
    if len(intro.split()) > MAX_INTRO_WORDS:
        raise InvalidAnswer("`intro` is one short sentence")
    if len(note.split()) > MAX_NOTE_WORDS:
        raise InvalidAnswer(f"`note` is at most {MAX_NOTE_WORDS} words")
    items = parsed.get("points") or []
    if not isinstance(items, list):
        raise InvalidAnswer("`points` must be a list")
    if len(items) > MAX_POINTS:
        raise InvalidAnswer(f"at most {MAX_POINTS} points")
    points = []
    for item in items:
        if not isinstance(item, dict):
            raise InvalidAnswer("each point must be an object with `text` and `story`")
        text = _text(item.get("text"), "text")
        story = item.get("story")
        if not text:
            raise InvalidAnswer("a point has no text")
        if len(text.split()) > MAX_WORDS:
            raise InvalidAnswer("a point is longer than 35 words")
        if not isinstance(story, int) or isinstance(story, bool) or not 1 <= story <= n_stories:
            raise InvalidAnswer(f"every point cites one of the stories 1 to {n_stories}")
        points.append(Point(text, story))
    if not points and not note:
        raise InvalidAnswer("give points, or say in `note` why there are none")
    return Answer(intro, tuple(points), note)


@dataclass(frozen=True)
class Answered:
    answer: Answer
    raw: str
    usd: float
    seconds: float
    retries: int


def answer(
    bedrock: Bedrock,
    model: ChatModel,
    index: StoryIndex,
    history: list[tuple[Turn, Answer]],
    question: str,
    stories: list[Story],
) -> Answered:
    """The model's answer; InvalidAnswer if its second try still breaks the rules. The
    first try's fault is sent back with the retry."""
    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": [{"text": prompt_text(index, history, question, stories)}],
        }
    ]
    usd = seconds = 0.0
    for attempt in range(2):
        reply = bedrock.converse(model, INSTRUCTIONS, messages, MAX_TOKENS + REASONING_TOKENS)
        usd, seconds = usd + reply.usd, seconds + reply.seconds
        try:
            checked = check(parse(reply.text), len(stories))
            return Answered(checked, reply.text, usd, seconds, attempt)
        except InvalidAnswer as fault:
            if attempt:
                raise
            messages += [
                {"role": "assistant", "content": [{"text": reply.text or "(empty)"}]},
                {"role": "user", "content": [{"text": f"{fault}. Answer again, JSON only."}]},
            ]
    raise AssertionError("unreachable")
