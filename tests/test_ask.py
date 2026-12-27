"""The news chat (ask/): its search, router and answers, and its model test
(validation/ask), without network: Bedrock is a stub. The public API: test_ask_service.py."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest

from ask import answer as answering
from ask import router
from ask.bedrock import MODELS, Bedrock, SpendCapReached
from ask.chat import ask, find_stories
from ask.index import DIMENSIONS, Query, StoryIndex, words
from ask.router import Route, Turn
from validation.ask import __main__ as test_run

ROOT = Path(__file__).resolve().parents[1]


def unit(*weights: float) -> list[float]:
    """A unit vector with the given first components."""
    v = np.zeros(DIMENSIONS, np.float32)
    v[: len(weights)] = weights
    return (v / np.linalg.norm(v)).tolist()


def story_row(story_id: str, title: str, **kw: Any) -> dict[str, Any]:
    row = {
        "story_id": story_id,
        "title": title,
        "other_titles": kw.pop("other_titles", []),
        "source_name": "outlet",
        "source_url": f"https://example.org/{story_id}",
        "n_stories": kw.pop("n_stories", 1),
        "importance": kw.pop("importance", 0.5),
        "news_type": kw.pop("news_type", "politics"),
        "news_type_name": "Politics",
        "geo_source": kw.pop("geo_source", "country"),
        "country_iso3": kw.pop("country_iso3", "ESP"),
        "country_name": "Spain",
        "continent_name": kw.pop("continent_name", "Europe"),
        "location_name": None,
        "lat": 40.0,
        "lon": -3.0,
        "first_seen": kw.pop("first_seen", datetime(2026, 12, 16, 10, tzinfo=UTC)),
        "last_seen": kw.pop("last_seen", datetime(2026, 12, 17, 10, tzinfo=UTC)),
        "embedding": kw.pop("embedding", unit(1)),
    }
    assert not kw, kw
    return row


def story_table(rows: list[dict[str, Any]]) -> pa.Table:
    """Rows as the export writes them (marts.srv_ask_stories)."""
    schema = pa.schema(
        [
            ("story_id", pa.string()),
            ("title", pa.string()),
            ("other_titles", pa.list_(pa.string())),
            ("source_name", pa.string()),
            ("source_url", pa.string()),
            ("n_stories", pa.int64()),
            ("importance", pa.float64()),
            ("news_type", pa.string()),
            ("news_type_name", pa.string()),
            ("geo_source", pa.string()),
            ("country_iso3", pa.string()),
            ("country_name", pa.string()),
            ("continent_name", pa.string()),
            ("location_name", pa.string()),
            ("lat", pa.float64()),
            ("lon", pa.float64()),
            ("first_seen", pa.timestamp("ms", tz="UTC")),
            ("last_seen", pa.timestamp("ms", tz="UTC")),
            ("embedding", pa.list_(pa.float32())),
        ]
    )
    return pa.Table.from_pylist(rows, schema=schema)


def make_index(rows: list[dict[str, Any]]) -> StoryIndex:
    return StoryIndex(story_table(rows))


class FakeClient:
    """Bedrock's runtime client: replies in order, embeddings by text."""

    def __init__(
        self, replies: list[str] | None = None, vectors: dict[str, list[float]] | None = None
    ):
        self.replies = list(replies or [])
        self.vectors = vectors or {}
        self.requests: list[dict[str, Any]] = []

    def converse(self, **request: Any) -> dict[str, Any]:
        self.requests.append(request)
        text = self.replies.pop(0)
        return {
            "output": {"message": {"content": [{"text": text}]}},
            "usage": {"inputTokens": 1000, "outputTokens": 200},
        }

    def invoke_model(self, modelId: str, body: str) -> dict[str, Any]:
        text = json.loads(body)["inputText"]
        payload = {"embedding": self.vectors.get(text, unit(1)), "inputTextTokenCount": 3}
        return {"body": io.BytesIO(json.dumps(payload).encode())}


# --- prompts are pinned: changing them means running the model test again -------------


@pytest.mark.parametrize("name", ["ANSWER.md", "ROUTER.md"])
def test_prompt_fingerprints(name: str) -> None:
    text = (ROOT / "ask" / name).read_bytes()
    assert hashlib.sha256(text).hexdigest() == PINNED[name], (
        f"ask/{name} changed: run the model test again, or the router check for ROUTER.md"
        " (validation/ask/PROTOCOL.md)"
    )


# --- the search ------------------------------------------------------------------------


def test_words_lowercase_without_short_words_or_digits() -> None:
    assert words("Sara Duterte's ICC trial in 2026, re-opened") == {
        "sara",
        "duterte",
        "icc",
        "trial",
        "reopened",
    }


def test_place_search_skips_stories_gdelt_placed() -> None:
    index = make_index(
        [
            story_row("a", "Spain story", importance=0.2),
            story_row("b", "Placed by GDELT", importance=0.9, geo_source="gdelt"),
            story_row("c", "French story", country_iso3="FRA", embedding=unit(0, 1)),
        ]
    )
    found = index.search(Query(countries=("ESP",)))
    assert [s.story_id for s in found] == ["a"]


def test_open_search_ranks_by_importance_and_merges_same_events() -> None:
    index = make_index(
        [
            story_row("a", "Floods in Valencia", importance=0.9, embedding=unit(1)),
            story_row(
                "b",
                "Valencia floods kill 3",
                importance=0.8,
                n_stories=4,
                embedding=unit(1, 0.1),
                first_seen=datetime(2026, 12, 15, 9, tzinfo=UTC),
            ),
            story_row("c", "Budget passes", importance=0.7, embedding=unit(0, 1)),
        ]
    )
    found = index.search(Query())
    assert [s.story_id for s in found] == ["a", "c"]
    floods = found[0]
    assert floods.headlines == ("Floods in Valencia", "Valencia floods kill 3")
    assert floods.n_headlines == 5
    assert floods.first_seen == datetime(2026, 12, 15, 9, tzinfo=UTC)


def test_search_words_need_closeness_or_a_shared_word() -> None:
    index = make_index(
        [
            # cosine with the search words: 0.71, 0.24, 0.24 and 0
            story_row("near", "Court hears witnesses", embedding=unit(1, 1)),
            story_row("word", "Duterte trial resumes", embedding=unit(0.25, 0, 1)),
            story_row("far", "Weather turns cold", embedding=unit(0.25, 0, 0, 1)),
            story_row("none", "Unrelated", embedding=unit(0, 0, 0, 0, 1)),
        ]
    )
    found = index.search(Query(search="Duterte trial"), unit(1))
    assert [s.story_id for s in found] == ["near", "word"]


def test_days_count_back_from_the_last_day() -> None:
    index = make_index(
        [
            story_row(
                "old",
                "Old",
                first_seen=datetime(2026, 12, 11, tzinfo=UTC),
                last_seen=datetime(2026, 12, 11, 5, tzinfo=UTC),
            ),
            story_row("new", "New", embedding=unit(0, 1)),
        ]
    )
    assert index.last_day.isoformat() == "2026-12-17"
    assert [s.story_id for s in index.search(Query(days_from=1, days_to=0))] == ["new"]
    assert [s.story_id for s in index.search(Query(days_from=6, days_to=6))] == ["old"]


def test_a_search_in_a_place_with_few_stories_also_looks_everywhere() -> None:
    index = make_index(
        [
            story_row(
                "here",
                "Duterte trial in Manila",
                country_iso3="PHL",
                continent_name="Asia",
                embedding=unit(1, 1),
            ),
            story_row(
                "hague", "Duterte trial at the ICC", country_iso3="NLD", embedding=unit(1, 0, 1)
            ),
        ]
    )
    bedrock = Bedrock(max_usd=1, client=FakeClient(vectors={"Duterte trial": unit(1)}))
    route = Route("English", "news", Query(countries=("PHL",), search="Duterte trial"))
    assert [s.story_id for s in find_stories(bedrock, index, route, [])] == ["here", "hague"]


# --- the router --------------------------------------------------------------------------


def test_route_keeps_what_the_index_knows() -> None:
    index = make_index([story_row("a", "A"), story_row("b", "B", country_iso3="FRA")])
    earlier = Turn("q", tuple(index.by_ids(["a", "b"])))
    route = router.to_route(
        {
            "language": "Spanish",
            "kind": "nonsense",
            "countries": ["ESP", "XXX", "ESP"],
            "continents": ["Atlantis", "Europe"],
            "news_types": ["sport", "gossip"],
            "days_from": 1,
            "days_to": 30,
            "search": "  ",
            "refs": [2, 3, True, "1"],
        },
        index,
        [earlier],
    )
    assert route.kind == "news"
    assert route.query == Query(
        countries=("ESP",), continents=("Europe",), news_types=("sport",), days_from=6, days_to=1
    )
    assert route.refs == (2,)


# --- the answer --------------------------------------------------------------------------


def test_check_accepts_a_good_answer() -> None:
    answer = answering.check(
        {
            "intro": "Here is what the headlines say:",
            "points": [{"text": "A.", "story": 2}],
            "note": "",
        },
        n_stories=3,
    )
    assert answer.points[0].story == 2


@pytest.mark.parametrize(
    ("parsed", "fault"),
    [
        ({"points": [{"text": "A [2].", "story": 2}]}, "story numbers"),
        ({"points": [{"text": "A.", "story": 4}]}, "stories 1 to 3"),
        ({"points": [{"text": "A.", "story": True}]}, "stories 1 to 3"),
        ({"points": [{"text": "word " * 46, "story": 1}]}, "longer than"),
        ({"points": [{"text": "A.", "story": 1}] * 7}, "at most 6"),
        ({"points": [], "note": ""}, "give points"),
        ({"intro": "word " * 31, "note": "x"}, "one short sentence"),
    ],
)
def test_check_refuses(parsed: dict[str, Any], fault: str) -> None:
    with pytest.raises(answering.InvalidAnswer, match=fault):
        answering.check(parsed, n_stories=3)


def test_ask_retries_once_with_the_fault() -> None:
    index = make_index([story_row("a", "Floods in Valencia")])
    route = Route("Spanish", "news", Query(countries=("ESP",)))
    good = json.dumps({"intro": "", "points": [{"text": "Inundaciones.", "story": 1}], "note": ""})
    client = FakeClient(["not json", good])
    bedrock = Bedrock(max_usd=1, client=client)
    result = ask(bedrock, MODELS["gpt-oss-120b"], index, [], "¿Qué pasa en España?", route=route)
    assert result.retries == 1
    assert result.turn().stories[0].story_id == "a"
    retry = client.requests[1]["messages"][-1]["content"][0]["text"]
    assert "no JSON object" in retry
    assert result.usd == pytest.approx(2 * MODELS["gpt-oss-120b"].cost(1000, 200))


def test_off_topic_gets_no_stories_and_a_note_for_the_model() -> None:
    index = make_index([story_row("a", "A")])
    route = Route("English", "off_topic", Query())
    client = FakeClient(['{"intro": "", "points": [], "note": "I answer about the news only."}'])
    result = ask(
        Bedrock(max_usd=1, client=client), MODELS["nova-pro"], index, [], "A poem", route=route
    )
    prompt = client.requests[0]["messages"][0]["content"][0]["text"]
    assert result.stories == ()
    assert "does not ask about the news" in prompt
    assert "none: no story fits" in prompt
    assert "temperature" in client.requests[0]["inferenceConfig"]


def test_kimi_is_sent_no_temperature() -> None:
    client = FakeClient(['{"note": "x"}'])
    Bedrock(max_usd=1, client=client).converse(
        MODELS["kimi-k3.1"], "s", [{"role": "user", "content": [{"text": "q"}]}], 10
    )
    assert "temperature" not in client.requests[0]["inferenceConfig"]


def test_spend_cap_reserves_the_worst_case() -> None:
    bedrock = Bedrock(max_usd=0.001, client=FakeClient(["x"]))
    with pytest.raises(SpendCapReached):
        bedrock.converse(
            MODELS["kimi-k3.1"], "s", [{"role": "user", "content": [{"text": "q"}]}], 7500
        )
    assert bedrock.usd == 0


# --- the questions and the scoring ------------------------------------------------------


def test_questions_are_as_registered() -> None:
    with (ROOT / "validation" / "ask" / "questions.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    test = [r for r in rows if r["set"] == "test"]
    assert len(test) == 40 and sum(r["set"] == "dev" for r in rows) == 10
    assert sum(r["expected"] == "decline" for r in test) == 5
    assert len({r["lang"] for r in test}) == 15


def _record(qid: str, expected: str, points: int, note: str = "") -> dict[str, Any]:
    story = {
        "story_id": "s1",
        "title": "Floods in Valencia",
        "other_titles": [],
        "n_headlines": 1,
        "news_type_name": "Disasters",
        "country_name": "Spain",
        "first_seen": "2026-12-16T10:00:00+00:00",
    }
    return {
        "id": qid,
        "kind": "country" if expected == "answer" else "unanswerable",
        "lang": "en",
        "expected": expected,
        "turns": [
            {
                "question": f"question {qid}",
                "stories": [story] if points else [],
                "answer": {
                    "intro": "Here is what the headlines say:" if points else "",
                    "points": [{"text": f"Point {n}.", "story": 1} for n in range(points)],
                    "note": note,
                },
                "usd": 0.001,
            }
        ],
    }


def test_label_and_score_pick_the_cheapest_passing_model(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    monkeypatch.setattr(test_run, "MIN_DECLINED", 1)
    monkeypatch.setattr(test_run, "MIN_LANGUAGE", 2)
    runs = tmp_path / "runs" / "test"
    runs.mkdir(parents=True)
    for model, usd in (("cheap", 0.001), ("dear", 0.01)):
        records = [_record("t01", "answer", 2), _record("t02", "decline", 0, "News only.")]
        for r in records:
            r["turns"][0]["usd"] = usd
        (runs / f"{model}.json").write_text(json.dumps(records))
    out = test_run.label("test", tmp_path)
    text = (out / "points.csv").read_text() + (out / "answers.csv").read_text()
    assert "cheap" not in text and "dear" not in text  # blind
    key = {r["row_id"]: r for r in csv.DictReader((out / "key.csv").open())}

    def fill(name: str, values) -> None:
        path = out / name
        rows = list(csv.DictReader(path.open()))
        for r in rows:
            r.update(values(r, key[r.get("sentence_id") or r["answer_id"]]))
        with path.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    # The cheap model's second point is unsupported: the dear one wins.
    fill(
        "points.csv",
        lambda r, k: {
            "label": "unsupported" if k["model"] == "cheap" and k["point"] == "2" else "supported"
        },
    )
    fill("framing.csv", lambda r, k: {"label": "supported"})
    fill(
        "answers.csv",
        lambda r, k: {
            "declined": "yes" if r["expected"] == "decline" else "",
            "language_ok": "yes",
        },
    )
    assert test_run.score("test", tmp_path) == "dear"
    assert "cheap" in capsys.readouterr().out


PINNED = {
    "ANSWER.md": "0e4a609898ad8528a4a9edd49108a66e0cee208bbb2cb796ea938a2ad5283b48",
    "ROUTER.md": "7de9d5ac3a98068e81e37ab3f49e51a36b2ad6551b7765b92ee7e7b7f49db5a9",
}
