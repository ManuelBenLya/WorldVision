"""The public news chat (ADR-0014): its limits in DynamoDB (moto), its HTTP API, its
stories read from the lake and its daily examples. Bedrock is a stub."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws
from test_ask import FakeClient, make_index, story_row, story_table, unit

from ask.bedrock import MODELS, Bedrock
from ask.examples import EXAMPLES, EXAMPLES_KEY, ExampleSource, answer_examples, write_examples
from ask.limits import LimitReached, Limits
from ask.service import Config, Service, lambda_entry
from ask.source import IndexSource, NoStories
from ask.turns import Said, turn_json
from ingestion.lake import open_lake
from serving.contract import build_manifest, write_manifest

TABLE = "worldvision-ask"
NOW = 1_797_552_000.0  # 2026-12-18 00:00 UTC
# Anonymous ids, as browsers keep them (web/src/ask/api.ts).
ME, YOU = "a" * 32, "b" * 32
MODEL = MODELS["gpt-oss-120b"]


class Clock:
    def __init__(self, now: float = NOW) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def dynamodb():
    with mock_aws():
        client = boto3.client("dynamodb", region_name="eu-west-1")
        client.create_table(
            TableName=TABLE,
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield client


def limits(client, clock=None, **kw: Any) -> Limits:
    options = {"questions_per_visitor": 3, "usd_per_day": 1.0, "usd_per_month": 5.0, "slots": 2}
    options |= kw
    return Limits(TABLE, client=client, clock=clock or Clock(), **options)


# --- limits ------------------------------------------------------------------------------


def test_a_visitor_has_three_questions_a_day(dynamodb) -> None:
    clock = Clock()
    lim = limits(dynamodb, clock)
    v = lim.visitor(ME)
    assert [lim.take_question(v) for _ in range(3)] == [2, 1, 0]
    with pytest.raises(LimitReached, match="visitor"):
        lim.take_question(v)
    lim.give_back_question(v)
    assert lim.questions_left(v) == 1
    assert lim.questions_left(lim.visitor(YOU)) == 3
    clock.now += 86_400  # the next UTC day
    assert lim.questions_left(lim.visitor(ME)) == 3


def test_visitor_keys_hide_the_id_and_change_every_day(dynamodb) -> None:
    clock = Clock()
    first, other = limits(dynamodb, clock), limits(dynamodb, clock)
    today = first.visitor(ME)
    assert today.startswith("2026-12-18#") and ME not in today
    assert other.visitor(ME) == today  # another function, the same salt
    clock.now += 86_400
    assert first.visitor(ME).split("#")[1] != today.split("#")[1]


def test_the_budget_reserves_then_settles(dynamodb) -> None:
    lim = limits(dynamodb)
    day = lim.reserve(0.15)
    lim.settle(day, 0.15, 0.07)
    assert lim.spent_today() == pytest.approx(0.07)
    for _ in range(6):
        lim.reserve(0.15)
    assert lim.spent_today() == pytest.approx(0.97)
    with pytest.raises(LimitReached, match="budget"):
        lim.reserve(0.15)


def test_the_month_has_its_own_cap_and_a_refused_question_touches_neither(dynamodb) -> None:
    clock = Clock()
    lim = limits(dynamodb, clock, usd_per_month=0.5)
    day = lim.reserve(0.15)
    lim.settle(day, 0.15, 0.10)
    lim.reserve(0.15)
    clock.now += 86_400  # another day, the same month
    lim.reserve(0.15)
    assert lim.spent_this_month() == pytest.approx(0.40)
    with pytest.raises(LimitReached, match="month"):
        lim.reserve(0.15)
    assert lim.spent_today() == pytest.approx(0.15)  # the day's budget was not touched
    assert lim.budget_spent(0.15) == "month"
    clock.now += 14 * 86_400  # 2027-01-02: a new month
    assert lim.budget_spent(0.15) is None
    lim.reserve(0.15)
    assert lim.spent_this_month() == pytest.approx(0.15)


def test_two_answers_at_a_time_and_stale_slots_are_taken_over(dynamodb) -> None:
    clock = Clock()
    lim = limits(dynamodb, clock)
    assert lim.take_slot("a") == 0
    assert lim.take_slot("b") == 1
    with pytest.raises(LimitReached, match="busy"):
        lim.take_slot("c")
    lim.free_slot(0, "a")
    clock.now += 60
    assert lim.take_slot("c") == 0
    clock.now += 61  # "b" never finished
    assert lim.take_slot("d") == 1
    lim.free_slot(1, "b")  # not its slot any more: nothing happens
    with pytest.raises(LimitReached):
        lim.take_slot("e")


def test_conversations_expire_after_a_day(dynamodb) -> None:
    clock = Clock()
    lim = limits(dynamodb, clock)
    lim.save_conversation("c" * 32, [{"question": "¿Qué pasa?"}])
    assert lim.conversation("c" * 32) == [{"question": "¿Qué pasa?"}]
    clock.now += 86_401
    assert lim.conversation("c" * 32) is None


# --- turns -------------------------------------------------------------------------------


def _answer(*stories: int, note: str = "") -> str:
    return json.dumps(
        {
            "intro": "From the headlines:",
            "points": [{"text": f"Point about story {n}.", "story": n} for n in stories],
            "note": note,
        }
    )


ROUTE = json.dumps({"language": "English", "kind": "news", "countries": ["ESP"]})


def _index():
    return make_index(
        [
            story_row("a", "Floods in Valencia", importance=0.9),
            story_row("b", "Budget passes", importance=0.8, embedding=unit(0, 1)),
            story_row("c", "Strike in Madrid", importance=0.7, embedding=unit(0, 0, 1)),
        ]
    )


def test_a_turn_numbers_its_stories_in_the_order_they_are_cited() -> None:
    from ask.chat import ask

    client = FakeClient([ROUTE, _answer(3, 1, 3)])
    result = ask(Bedrock(max_usd=1, client=client), MODEL, _index(), [], "Spain?")
    turn = turn_json(result)
    assert [s["story_id"] for s in turn["stories"]] == ["c", "a"]
    assert [p["story"] for p in turn["points"]] == [1, 2, 1]
    said = Said.from_json(json.loads(json.dumps(turn)))
    assert [s.story_id for s in said.turn().stories] == ["c", "a"]
    assert said.answer.points[1].text == "Point about story 1."


# --- the service -------------------------------------------------------------------------


class FixedSource:
    def __init__(self, index) -> None:
        self.index, self.data_until = index, "2026-12-17T23:45:00+00:00"

    def get(self):
        if self.index is None:
            raise NoStories("none")
        return self.index


class FixedExamples:
    def __init__(self, turns: dict[str, dict] | None = None) -> None:
        self.turns = turns or {}

    def turn(self, example_id: str):
        return self.turns.get(example_id)


def make_service(dynamodb, replies: list[str], *, index="default", examples=None, **config):
    client = FakeClient(replies)
    service = Service(
        config=Config(table=TABLE, **config),
        limits=limits(
            dynamodb,
            usd_per_day=config.get("usd_per_day", 1.0),
            usd_per_month=config.get("usd_per_month", 5.0),
        ),
        stories=FixedSource(_index() if index == "default" else index),
        examples=FixedExamples(examples),
        new_bedrock=lambda max_usd: Bedrock(max_usd=max_usd, client=client),
        model=MODEL,
    )
    return service, client


def post(service: Service, body: dict | bytes, visitor: str = ME):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return service.handle("POST", "/api/ask", visitor, raw, "request-1")


def test_a_question_is_answered_and_its_conversation_kept(dynamodb) -> None:
    service, _ = make_service(dynamodb, [ROUTE, _answer(1, 2), ROUTE, _answer(1)])
    status, body = post(service, {"question": "What happened in Spain?"})
    assert status == 200, body
    assert body["questions_left"] == 2
    assert body["model"] == "Kimi K3.1"
    assert [s["story_id"] for s in body["turn"]["stories"]] == ["a", "b"]
    assert service.limits.spent_today() == pytest.approx(2 * MODEL.cost(1000, 200), abs=1e-6)

    status, follow = post(
        service, {"question": "Tell me more about the first", "conversation": body["conversation"]}
    )
    assert status == 200, follow
    assert follow["conversation"] == body["conversation"]
    assert follow["questions_left"] == 1
    kept = service.limits.conversation(body["conversation"])
    assert [t["question"] for t in kept] == [
        "What happened in Spain?",
        "Tell me more about the first",
    ]


def test_a_follow_up_to_an_example_starts_from_its_answer(dynamodb) -> None:
    from ask.chat import ask

    example = turn_json(
        ask(
            Bedrock(max_usd=1, client=FakeClient([ROUTE, _answer(2)])),
            MODEL,
            _index(),
            [],
            "What happened in Spain?",
        )
    )
    service, client = make_service(dynamodb, [ROUTE, _answer(1)], examples={"spain": example})
    status, body = post(service, {"question": "And then?", "example": "spain"})
    assert status == 200, body
    router_prompt = client.requests[0]["messages"][0]["content"][0]["text"]
    assert "Q: What happened in Spain?" in router_prompt and "Budget passes" in router_prompt
    assert len(service.limits.conversation(body["conversation"])) == 2


def test_the_fourth_question_of_the_day_is_refused(dynamodb) -> None:
    service, _ = make_service(dynamodb, [ROUTE, _answer(1)] * 3)
    for _ in range(3):
        assert post(service, {"question": "Spain?"})[0] == 200
    status, body = post(service, {"question": "Spain?"})
    assert (status, body["error"], body["questions_left"]) == (429, "visitor", 0)
    # Another browser is another visitor.
    assert service.handle("GET", "/api/quota", YOU, b"", "r")[1]["questions_left"] == 3


def test_a_spent_budget_refuses_and_gives_the_question_back(dynamodb) -> None:
    service, client = make_service(dynamodb, [], usd_per_day=0.10)
    status, body = post(service, {"question": "Spain?"})
    assert (status, body["error"], body["questions_left"]) == (429, "budget", 3)
    assert client.requests == []
    quota = service.handle("GET", "/api/quota", ME, b"", "r")[1]
    assert quota == {
        "questions_left": 3,
        "questions_per_day": 3,
        "budget_left": False,
        "budget_spent": "day",
    }


def test_a_spent_month_refuses_and_says_so(dynamodb) -> None:
    service, client = make_service(dynamodb, [], usd_per_month=0.10)
    status, body = post(service, {"question": "Spain?"})
    assert (status, body["error"], body["questions_left"]) == (429, "month", 3)
    assert "month" in body["message"] and client.requests == []
    quota = service.handle("GET", "/api/quota", ME, b"", "r")[1]
    assert (quota["budget_left"], quota["budget_spent"]) == (False, "month")


def test_a_failed_answer_does_not_count(dynamodb) -> None:
    service, _ = make_service(dynamodb, [ROUTE, "no json", "still none"])
    status, body = post(service, {"question": "Spain?"})
    assert (status, body["error"]) == (502, "answer_failed")
    assert service.limits.questions_left(service._visitor(ME)) == 3
    # What the two tries cost stays spent; the slot is free again.
    assert service.limits.spent_today() == pytest.approx(3 * MODEL.cost(1000, 200), abs=1e-6)
    assert service.limits.take_slot("x") == 0


def test_no_stories_yet(dynamodb) -> None:
    service, _ = make_service(dynamodb, [], index=None)
    status, body = post(service, {"question": "Spain?"})
    assert (status, body["error"]) == (503, "no_stories")


@pytest.mark.parametrize(
    ("body", "status", "message"),
    [
        (b"not json", 400, "JSON"),
        ({"question": "  "}, 400, "Ask a question"),
        ({"question": "x" * 301}, 400, "300 characters"),
        ({"question": "q", "conversation": "../../etc"}, 400, "Unknown conversation"),
        ({"question": "q", "example": "DROP TABLE"}, 400, "Unknown example"),
        ({"question": "q", "conversation": "a" * 32}, 409, "expired"),
        ({"question": "q", "example": "gone"}, 409, "replaced"),
    ],
)
def test_bad_requests(dynamodb, body, status: int, message: str) -> None:
    service, client = make_service(dynamodb, [])
    got, payload = post(service, body)
    assert got == status and message in payload["message"]
    assert client.requests == []


def test_a_conversation_has_at_most_three_questions(dynamodb) -> None:
    service, _ = make_service(dynamodb, [])
    service.limits.save_conversation("b" * 32, [{"question": "q"}] * 3)
    status, body = post(service, {"question": "q", "conversation": "b" * 32})
    assert status == 409 and "at most 3" in body["message"]


def test_routes_and_methods(dynamodb) -> None:
    service, _ = make_service(dynamodb, [])
    assert service.handle("GET", "/api/ask", ME, b"", "r")[0] == 405
    assert service.handle("GET", "/api/nothing", ME, b"", "r")[0] == 404
    # Only an id shaped like the ones browsers draw: 32 lowercase hex digits.
    for visitor in (None, "", "203.0.113.7", "A" * 32, "a" * 33):
        assert service.handle("GET", "/api/quota", visitor, b"", "r")[0] == 400


# --- the Lambda entry --------------------------------------------------------------------


def test_lambda_entry_reads_a_function_url_event(dynamodb, monkeypatch) -> None:
    import ask.service as module

    service, _ = make_service(dynamodb, [ROUTE, _answer(1)])
    monkeypatch.setattr(module, "_service", service)
    event = {
        "rawPath": "/api/ask",
        "headers": {"X-Visitor-Id": ME},
        "requestContext": {"http": {"method": "POST"}},
        "isBase64Encoded": True,
        "body": base64.b64encode(json.dumps({"question": "¿España?"}).encode()).decode(),
    }
    response = lambda_entry(event)
    assert response["statusCode"] == 200
    assert response["headers"]["cache-control"] == "no-store"
    assert json.loads(response["body"])["turn"]["question"] == "¿España?"


# --- the stories in the lake -------------------------------------------------------------


def _export(lake, run_id: str, rows: list[dict]) -> None:
    from serving.contract import ASK_TABLES, describe_table

    key = f"ask/runs/{run_id}/stories"
    lake.write_parquet(story_table(rows), f"{key}/data_0.parquet")
    manifest = build_manifest(
        run_id, None, {"stories": describe_table(lake, "ask", key, ASK_TABLES["stories"])}
    )
    write_manifest(lake, "ask", manifest)


def test_the_index_is_read_from_the_export_and_reloaded_on_a_new_run(tmp_path: Path) -> None:
    lake = open_lake(str(tmp_path))
    clock = Clock(0)
    source = IndexSource(lake, check_every=300, clock=clock)
    with pytest.raises(NoStories):
        source.get()
    _export(lake, "20261217T100000Z", [story_row("a", "A")])
    assert source.get().n == 1
    _export(lake, "20261217T110000Z", [story_row("a", "A"), story_row("b", "B")])
    assert source.get().n == 1  # checked less than five minutes ago
    clock.now += 300
    assert source.get().n == 2 and source.run_id == "20261217T110000Z"


# --- the examples ------------------------------------------------------------------------


class ByPrompt(FakeClient):
    """Examples are answered in parallel: each reply follows from its request. The first
    example's answer is broken twice, so it is left out."""

    def converse(self, **request: Any) -> dict[str, Any]:
        from ask import answer as answering

        text = request["messages"][0]["content"][0]["text"]
        if request["system"][0]["text"] != answering.INSTRUCTIONS:
            reply = ROUTE
        elif EXAMPLES[0].question in text:
            reply = "broken"
        else:
            reply = _answer(1)
        self.replies = [reply]
        return super().converse(**request)


def test_examples_are_answered_and_stored(tmp_path: Path) -> None:
    lake = open_lake(str(tmp_path))
    examples = answer_examples(
        Bedrock(max_usd=1, client=ByPrompt()), MODEL, _index(), "2026-12-17T23:45:00+00:00"
    )
    assert [e["id"] for e in examples["examples"]] == [e.example_id for e in EXAMPLES[1:]]
    write_examples(lake, examples)
    stored = json.loads((tmp_path / EXAMPLES_KEY).read_text())
    assert stored["model"] == "Kimi K3.1"
    source = ExampleSource(lake)
    assert source.turn("spain")["question"] == "¿Qué ha pasado en España estos días?"
    assert source.turn("world") is None
