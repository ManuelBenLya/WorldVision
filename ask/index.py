"""The stories the chat answers from, and the search over them.

One row per map point of the 7-day window: its headline and up to three other headlines
about the same event (ADR-0012), outlet and link, news type, place, importance, the days
it was in the news and the Titan vector of its representative headline.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

DIMENSIONS = 512
LIMIT = 20  # stories per question: about 2,000 tokens of headlines
# Search words find stories by three signals. Titan's cosine between a short search
# phrase and a headline about it is only about 0.3 to 0.7 (a single word, less), and on
# its own it favours opinion pieces whose words are close; so the share of the search
# words the headline contains, and the story's importance, are added to it.
MIN_SIMILARITY = 0.20
MATCH_WEIGHT = 0.15
IMPORTANCE_WEIGHT = 0.05
# Map points the grouping kept apart (it compares stories of 48 hours, ADR-0012) but that
# are this close become one story in an answer, with the other's headline added.
SAME_EVENT = 0.60
MAX_OTHER_TITLES = 5
WINDOW_DAYS = 7

COLUMNS = (
    "story_id",
    "title",
    "other_titles",
    "source_name",
    "source_url",
    "n_stories",
    "importance",
    "news_type",
    "news_type_name",
    "geo_source",
    "country_iso3",
    "country_name",
    "continent_name",
    "location_name",
    "lat",
    "lon",
    "first_seen",
    "last_seen",
    "embedding",
)


@dataclass(frozen=True)
class Story:
    story_id: str
    title: str
    other_titles: tuple[str, ...]
    source_name: str | None
    source_url: str | None
    n_headlines: int
    news_type: str
    news_type_name: str
    country_iso3: str | None
    country_name: str | None
    location_name: str | None
    lat: float | None
    lon: float | None
    first_seen: datetime
    last_seen: datetime

    @property
    def headlines(self) -> tuple[str, ...]:
        return (self.title, *self.other_titles)


@dataclass(frozen=True)
class Query:
    """What to look for. Days count back from the window's last day: 0 is that day."""

    countries: tuple[str, ...] = ()
    continents: tuple[str, ...] = ()
    news_types: tuple[str, ...] = ()
    days_from: int = WINDOW_DAYS - 1
    days_to: int = 0
    search: str | None = None

    @property
    def is_open(self) -> bool:
        """No place, type or search words: the most important stories of the days."""
        return not (self.countries or self.continents or self.news_types or self.search)


WORD = re.compile(r"[^\W\d_]{3,}")


def words(text: str) -> set[str]:
    """Lowercase words of three letters or more, hyphens and accents kept apart."""
    return {w.lower() for w in WORD.findall(text.replace("-", ""))}


def _text(table: pa.Table, name: str) -> np.ndarray:
    return np.asarray(table[name].to_pylist(), dtype=object)


class StoryIndex:
    def __init__(self, table: pa.Table) -> None:
        table = table.select(list(COLUMNS))
        self.n = table.num_rows
        self.story_id = _text(table, "story_id")
        self.title = _text(table, "title")
        self.other_titles = table["other_titles"].to_pylist()
        self.source_name = _text(table, "source_name")
        self.source_url = _text(table, "source_url")
        self.n_stories = table["n_stories"].fill_null(1).to_numpy()
        self.importance = table["importance"].fill_null(0.0).to_numpy()
        self.news_type = _text(table, "news_type")
        self.news_type_name = _text(table, "news_type_name")
        self.geo_source = _text(table, "geo_source")
        self.country_iso3 = _text(table, "country_iso3")
        self.country_name = _text(table, "country_name")
        self.continent_name = _text(table, "continent_name")
        self.location_name = _text(table, "location_name")
        self.lat = table["lat"].to_pylist()
        self.lon = table["lon"].to_pylist()
        self.first_seen = table["first_seen"].cast(pa.timestamp("ms")).to_numpy()
        self.last_seen = table["last_seen"].cast(pa.timestamp("ms")).to_numpy()
        # Stories without a vector get zeros: they are never found by search words.
        embedding = table["embedding"]
        self.vectors = np.zeros((self.n, DIMENSIONS), np.float16)
        present = np.flatnonzero(pc.invert(pc.is_null(embedding)).to_numpy(zero_copy_only=False))
        if len(present):
            flat = pc.list_flatten(embedding.take(pa.array(present))).to_numpy()
            self.vectors[present] = flat.reshape(-1, DIMENSIONS)
        self.last_day: date = (
            self.last_seen.max().astype("datetime64[ms]").astype(datetime).date()
            if self.n
            else datetime.now(UTC).date()
        )
        self.countries = frozenset(c for c in self.country_iso3 if c)
        self.continents = frozenset(c for c in self.continent_name if c)

    @classmethod
    def from_parquet(cls, source: str | pa.NativeFile) -> StoryIndex:
        return cls(pq.read_table(source, columns=list(COLUMNS)))

    def day(self, days_back: int) -> date:
        return self.last_day - timedelta(days=days_back)

    def story(self, i: int) -> Story:
        def when(value: np.datetime64) -> datetime:
            return value.astype("datetime64[ms]").astype(datetime).replace(tzinfo=UTC)

        return Story(
            story_id=self.story_id[i],
            title=self.title[i],
            other_titles=tuple(self.other_titles[i] or ()),
            source_name=self.source_name[i],
            source_url=self.source_url[i],
            n_headlines=int(self.n_stories[i]),
            news_type=self.news_type[i],
            news_type_name=self.news_type_name[i],
            country_iso3=self.country_iso3[i],
            country_name=self.country_name[i],
            location_name=self.location_name[i],
            lat=self.lat[i],
            lon=self.lon[i],
            first_seen=when(self.first_seen[i]),
            last_seen=when(self.last_seen[i]),
        )

    def by_ids(self, ids: Sequence[str]) -> list[Story]:
        where = {story_id: i for i, story_id in enumerate(self.story_id)}
        return [self.story(where[s]) for s in ids if s in where]

    def search(
        self, query: Query, vector: Sequence[float] | None = None, limit: int = LIMIT
    ) -> list[Story]:
        """The stories that fit the query: by closeness to the search words when there
        are some, else by importance.

        A place keeps only stories whose country the LLM read in the headline: GDELT's
        own guess (``geo_source`` gdelt) is wrong too often to answer "what happened in
        X" (ADR-0013)."""
        mask = np.ones(self.n, dtype=bool)
        if query.countries or query.continents:
            place = np.isin(self.country_iso3, list(query.countries)) | np.isin(
                self.continent_name, list(query.continents)
            )
            mask &= place & (self.geo_source != "gdelt")
        if query.news_types:
            mask &= np.isin(self.news_type, list(query.news_types))
        start = np.datetime64(self.day(query.days_from), "ms")
        end = np.datetime64(self.day(query.days_to) + timedelta(days=1), "ms")
        mask &= (self.last_seen >= start) & (self.first_seen < end)
        rows = np.flatnonzero(mask)
        if vector is not None and query.search:
            similarity = self.vectors[rows].astype(np.float32) @ np.asarray(vector, np.float32)
            wanted = words(query.search)
            match = np.array(
                [len(wanted & words(self.title[i])) / len(wanted) if wanted else 0.0 for i in rows]
            )
            keep = (similarity >= MIN_SIMILARITY) & ((similarity >= 0.3) | (match > 0))
            rows = rows[keep]
            score = (
                similarity[keep]
                + MATCH_WEIGHT * match[keep]
                + IMPORTANCE_WEIGHT * self.importance[rows]
            )
            order = np.argsort(-score, kind="stable")
        else:
            order = np.argsort(-self.importance[rows], kind="stable")
        return self._merge_same_events(rows[order[: limit * 3]], limit)

    def _merge_same_events(self, rows: np.ndarray, limit: int) -> list[Story]:
        """The first ``limit`` stories, each later story about the same event as an
        earlier one folded into it."""
        chosen: list[int] = []  # positions in rows
        merged: dict[int, list[int]] = {}
        vectors = self.vectors[rows].astype(np.float32)
        for k in range(len(rows)):
            if chosen and vectors[k].any():
                similarity = vectors[chosen] @ vectors[k]
                best = int(np.argmax(similarity))
                if similarity[best] >= SAME_EVENT:
                    merged[chosen[best]].append(int(rows[k]))
                    continue
            if len(chosen) < limit:
                chosen.append(k)
                merged[k] = []
        stories = []
        for k in chosen:
            story = self.story(int(rows[k]))
            for other in merged[k]:
                titles = [self.title[other], *(self.other_titles[other] or ())]
                extra = [t for t in titles if t not in story.headlines]
                story = replace(
                    story,
                    other_titles=(*story.other_titles, *extra)[:MAX_OTHER_TITLES],
                    n_headlines=story.n_headlines + int(self.n_stories[other]),
                    first_seen=min(story.first_seen, self.story(other).first_seen),
                )
            stories.append(story)
        return stories
