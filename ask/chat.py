"""One turn of the chat: route the question, find its stories, answer it."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Protocol

from ask import answer as answering
from ask import router
from ask.answer import Answer
from ask.bedrock import Bedrock, ChatModel
from ask.index import LIMIT, Story, StoryIndex
from ask.router import Route, Turn

FEW = 5  # fewer stories than this for search words in a place: search everywhere too

# What the answering model is told when the router finds no news question in the message.
OUTSIDE = {
    "out_of_window": "a note for you, not for the visitor: the question asks about a time "
    "before these days of news",
    "off_topic": "a note for you, not for the visitor: the message does not ask about the news",
}


@dataclass(frozen=True)
class Result:
    question: str
    route: Route
    stories: tuple[Story, ...]
    answer: Answer
    raw: str
    usd: float  # the answering model's calls
    seconds: float
    retries: int

    def turn(self) -> Turn:
        """What the next turn remembers: the question and the stories the answer cited,
        in the answer's order."""
        cited = dict.fromkeys(self.stories[p.story - 1] for p in self.answer.points)
        return Turn(self.question, tuple(cited))


class Earlier(Protocol):
    """An earlier turn of the conversation: a fresh Result, or one read back from where
    the conversation is kept (ask/service.py)."""

    @property
    def answer(self) -> Answer: ...

    def turn(self) -> Turn: ...


def find_stories(
    bedrock: Bedrock, index: StoryIndex, route: Route, history: list[Turn]
) -> list[Story]:
    """The stories of the previous answer the question refers to, then the search's."""
    if route.kind != "news":
        return []
    referred = [history[-1].stories[n - 1] for n in route.refs] if history else []
    if referred and route.query.is_open:
        return referred
    query = route.query
    if query.search:
        # Search words carry the topic: a news type on top of them only loses stories.
        query = replace(query, news_types=())
        vector = bedrock.embed(query.search)
        found = index.search(query, vector)
        if len(found) < FEW and (query.countries or query.continents):
            # The LLM may have placed the stories elsewhere (a trial in The Hague).
            wider = index.search(replace(query, countries=(), continents=()), vector)
            found += _new(wider, found)[: LIMIT - len(found)]
    else:
        found = index.search(query)
        if not found and query.news_types:
            found = index.search(replace(query, news_types=()))
    return referred + _new(found, referred)


def _new(stories: list[Story], seen: list[Story]) -> list[Story]:
    """The stories not seen yet, by id: a search may fold other headlines into a story
    another search returned alone."""
    ids = {s.story_id for s in seen}
    return [s for s in stories if s.story_id not in ids]


def ask(
    bedrock: Bedrock,
    model: ChatModel,
    index: StoryIndex,
    history: list[Earlier],
    question: str,
    *,
    route: Route | None = None,
    stories: list[Story] | None = None,
) -> Result:
    """Answer one question. ``route`` and ``stories`` can be given to answer several
    models from the same search (the model test)."""
    turns = [r.turn() for r in history]
    if route is None:
        route = router.route(bedrock, index, turns, question)
    if stories is None:
        stories = find_stories(bedrock, index, route, turns)
    asked = question
    if route.kind in OUTSIDE:
        asked = f"{question}\n({OUTSIDE[route.kind]})"
    answered = answering.answer(
        bedrock,
        model,
        index,
        [(r.turn(), r.answer) for r in history],
        asked,
        stories,
    )
    return Result(
        question=question,
        route=route,
        stories=tuple(stories),
        answer=answered.answer,
        raw=answered.raw,
        usd=answered.usd,
        seconds=answered.seconds,
        retries=answered.retries,
    )
