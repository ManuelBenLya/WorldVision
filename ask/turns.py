"""A turn of the chat as the browser receives it and as the conversation keeps it.

Only the stories the answer cites travel, numbered in the order the answer first cites
them, so a point's ``story`` is the marker the map draws for it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ask.answer import Answer, Point
from ask.chat import Result
from ask.index import Story
from ask.router import Turn


def story_json(story: Story) -> dict[str, Any]:
    return {
        "story_id": story.story_id,
        "title": story.title,
        "other_titles": list(story.other_titles),
        "source_name": story.source_name,
        "source_url": story.source_url,
        "n_headlines": story.n_headlines,
        "news_type": story.news_type,
        "news_type_name": story.news_type_name,
        "country_iso3": story.country_iso3,
        "country_name": story.country_name,
        "location_name": story.location_name,
        "lat": story.lat,
        "lon": story.lon,
        "first_seen": story.first_seen.isoformat(),
        "last_seen": story.last_seen.isoformat(),
    }


def story_from_json(data: dict[str, Any]) -> Story:
    return Story(
        story_id=data["story_id"],
        title=data["title"],
        other_titles=tuple(data["other_titles"]),
        source_name=data["source_name"],
        source_url=data["source_url"],
        n_headlines=data["n_headlines"],
        news_type=data["news_type"],
        news_type_name=data["news_type_name"],
        country_iso3=data["country_iso3"],
        country_name=data["country_name"],
        location_name=data["location_name"],
        lat=data["lat"],
        lon=data["lon"],
        first_seen=datetime.fromisoformat(data["first_seen"]),
        last_seen=datetime.fromisoformat(data["last_seen"]),
    )


def turn_json(result: Result) -> dict[str, Any]:
    """The question, the answer and the stories it cites, renumbered from 1 in the order
    of first citation."""
    cited: list[Story] = []
    numbers: dict[str, int] = {}
    points = []
    for point in result.answer.points:
        story = result.stories[point.story - 1]
        if story.story_id not in numbers:
            cited.append(story)
            numbers[story.story_id] = len(cited)
        points.append({"text": point.text, "story": numbers[story.story_id]})
    return {
        "question": result.question,
        "intro": result.answer.intro,
        "points": points,
        "note": result.answer.note,
        "stories": [story_json(s) for s in cited],
    }


@dataclass(frozen=True)
class Said:
    """An earlier turn read back from its JSON: what chat.ask needs of it."""

    question: str
    stories: tuple[Story, ...]
    answer: Answer

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Said:
        return cls(
            question=data["question"],
            stories=tuple(story_from_json(s) for s in data["stories"]),
            answer=Answer(
                intro=data["intro"],
                points=tuple(Point(p["text"], p["story"]) for p in data["points"]),
                note=data["note"],
            ),
        )

    def turn(self) -> Turn:
        cited = dict.fromkeys(self.stories[p.story - 1] for p in self.answer.points)
        return Turn(self.question, tuple(cited))
