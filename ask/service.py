"""The chat's HTTP API (ADR-0014), served by a Lambda function URL behind CloudFront.

- ``POST /api/ask`` with ``{"question": ..., "conversation"?: id, "example"?: id}``
  answers one question: a new conversation, a follow-up of one (``conversation``), or a
  follow-up of an example answer (``example``). It replies with the turn, the
  conversation's id and the visitor's questions left today.
- ``GET /api/quota`` tells the visitor's questions left, and whether the day's budget is
  spent, without asking anything.

Both need the ``x-visitor-id`` header: the anonymous random id (32 hex digits) the
visitor's browser keeps. It only shares the day's budget out fairly: a script can send a
new id with every request, and the day's budget still caps what it costs.

Before a question costs anything it must pass, in this order: the visitor's daily
questions, the day's budget (a fixed reservation, settled with the actual cost after),
and a free slot among the answers in progress (ask/limits.py). A question that is not
answered is given back.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ask.answer import InvalidAnswer
from ask.bedrock import ANSWER_MODEL, ANSWER_MODEL_NAME, Bedrock, ChatModel, SpendCapReached
from ask.chat import ask
from ask.examples import ExampleSource, answer_examples, write_examples
from ask.limits import LimitReached, Limits
from ask.source import IndexSource, NoStories
from ask.turns import Said, turn_json

log = logging.getLogger(__name__)

MAX_QUESTION_CHARS = 300
MAX_TURNS = 3  # a question and two follow-ups: a visitor's day
ID = re.compile(r"^[0-9a-f]{32}$")
EXAMPLE_ID = re.compile(r"^[a-z]{1,20}$")

MESSAGES = {
    "visitor": "You have asked today's questions. Come back tomorrow (UTC).",
    "budget": "The chat has spent today's budget. Come back tomorrow (UTC).",
    "month": "The chat has spent this month's budget. Come back next month (UTC).",
    "busy": "The chat is answering other visitors. Try again in a minute.",
}


@dataclass(frozen=True)
class Config:
    table: str
    questions_per_visitor: int = 3
    usd_per_day: float = 1.0
    # Keeps the free plan's credits until it ends (ADR-0014 amendment): about 75 answers.
    usd_per_month: float = 5.0
    # Reserved per question before it is answered. The most a test answer cost was $0.10.
    reserve_usd: float = 0.15
    # Bedrock's own stop for one question: two tries of the answering model at their
    # longest, the router and the search phrase.
    max_usd_per_question: float = 0.35
    slots: int = 2
    examples_max_usd: float = 0.75

    @classmethod
    def from_env(cls) -> Config:
        env = os.environ
        return cls(
            table=env["WORLDVISION_ASK_TABLE"],
            questions_per_visitor=int(env.get("WORLDVISION_ASK_QUESTIONS_PER_VISITOR", 3)),
            usd_per_day=float(env.get("WORLDVISION_ASK_USD_PER_DAY", 1.0)),
            usd_per_month=float(env.get("WORLDVISION_ASK_USD_PER_MONTH", 5.0)),
            slots=int(env.get("WORLDVISION_ASK_SLOTS", 2)),
            examples_max_usd=float(env.get("WORLDVISION_ASK_EXAMPLES_MAX_USD", 0.75)),
        )


class BadRequest(ValueError):
    pass


class Conflict(ValueError):
    pass


@dataclass
class Service:
    config: Config
    limits: Limits
    stories: IndexSource
    examples: ExampleSource
    new_bedrock: Callable[[float], Bedrock]
    model: ChatModel = ANSWER_MODEL
    new_id: Callable[[], str] = lambda: secrets.token_hex(16)

    def handle(
        self, method: str, path: str, visitor_id: str | None, body: bytes, request_id: str
    ) -> tuple[int, dict[str, Any]]:
        route = path.rstrip("/")
        try:
            if route == "/api/ask" and method == "POST":
                return self._ask(visitor_id, body, request_id)
            if route == "/api/quota" and method == "GET":
                return self._quota(visitor_id)
            if route in ("/api/ask", "/api/quota"):
                return 405, {"error": "method", "message": f"{method} is not allowed here."}
            return 404, {"error": "not_found", "message": "No such endpoint."}
        except BadRequest as exc:
            return 400, {"error": "bad_request", "message": str(exc)}
        except Conflict as exc:
            return 409, {"error": "conversation", "message": str(exc)}

    def _visitor(self, visitor_id: str | None) -> str:
        if not visitor_id or not ID.match(visitor_id):
            raise BadRequest("The request has no visitor id: reload the page.")
        return self.limits.visitor(visitor_id)

    def _quota(self, visitor_id: str | None) -> tuple[int, dict[str, Any]]:
        spent = self.limits.budget_spent(self.config.reserve_usd)
        return 200, {
            "questions_left": self.limits.questions_left(self._visitor(visitor_id)),
            "questions_per_day": self.config.questions_per_visitor,
            "budget_left": spent is None,
            # Which budget is spent, so the page says when questions open again.
            "budget_spent": {"budget": "day", "month": "month"}.get(spent or ""),
        }

    def _request(self, body: bytes) -> tuple[str, str | None, str | None]:
        try:
            data = json.loads(body or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise BadRequest("The body must be JSON.") from None
        if not isinstance(data, dict):
            raise BadRequest("The body must be a JSON object.")
        question = data.get("question")
        if not isinstance(question, str) or not question.strip():
            raise BadRequest("Ask a question.")
        question = " ".join(question.split())
        if len(question) > MAX_QUESTION_CHARS:
            raise BadRequest(f"A question has at most {MAX_QUESTION_CHARS} characters.")
        conversation, example = data.get("conversation"), data.get("example")
        if conversation is not None and not (
            isinstance(conversation, str) and ID.match(conversation)
        ):
            raise BadRequest("Unknown conversation.")
        if example is not None and not (isinstance(example, str) and EXAMPLE_ID.match(example)):
            raise BadRequest("Unknown example.")
        return question, conversation, example

    def _history(self, conversation: str | None, example: str | None) -> list[dict[str, Any]]:
        if conversation:
            turns = self.limits.conversation(conversation)
            if turns is None:
                raise Conflict("This conversation has expired: start a new one.")
        elif example:
            turn = self.examples.turn(example)
            if turn is None:
                raise Conflict("This example has been replaced: start a new conversation.")
            turns = [turn]
        else:
            turns = []
        if len(turns) >= MAX_TURNS:
            raise Conflict(f"A conversation has at most {MAX_TURNS} questions: start a new one.")
        return turns

    def _ask(
        self, visitor_id: str | None, body: bytes, request_id: str
    ) -> tuple[int, dict[str, Any]]:
        question, conversation, example = self._request(body)
        visitor = self._visitor(visitor_id)
        history = self._history(conversation, example)
        reserved = self.config.reserve_usd
        try:
            left = self.limits.take_question(visitor)
        except LimitReached as exc:
            return self._refused(exc.reason, question, 0)
        try:
            day = self.limits.reserve(reserved)
        except LimitReached as exc:
            self.limits.give_back_question(visitor)
            return self._refused(exc.reason, question, left + 1)
        try:
            slot = self.limits.take_slot(request_id)
        except LimitReached as exc:
            self.limits.give_back_question(visitor)
            self.limits.settle(day, reserved, 0.0)
            return self._refused(exc.reason, question, left + 1)

        bedrock: Bedrock | None = None
        try:
            index = self.stories.get()
            bedrock = self.new_bedrock(self.config.max_usd_per_question)
            result = ask(bedrock, self.model, index, [Said.from_json(t) for t in history], question)
            turn = turn_json(result)
            conversation = conversation or self.new_id()
            self.limits.save_conversation(conversation, [*history, turn])
        except Exception as exc:
            self.limits.give_back_question(visitor)
            return self._failed(exc, question)
        finally:
            self.limits.free_slot(slot, request_id)
            self.limits.settle(day, reserved, bedrock.usd if bedrock else 0.0)

        log.info(
            json.dumps(
                {
                    "question": question,
                    "status": "answered",
                    "route": result.route.kind,
                    "stories": len(result.stories),
                    "points": len(result.answer.points),
                    "usd": round(bedrock.usd, 5),
                    "seconds": round(result.seconds, 1),
                    "follow_up": bool(history),
                },
                ensure_ascii=False,
            )
        )
        return 200, {
            "conversation": conversation,
            "questions_left": left,
            "turn": turn,
            "model": ANSWER_MODEL_NAME,
            "data_until_utc": self.stories.data_until,
        }

    @staticmethod
    def _refused(reason: str, question: str, left: int) -> tuple[int, dict[str, Any]]:
        log.info(json.dumps({"question": question, "status": reason}, ensure_ascii=False))
        return 429, {"error": reason, "message": MESSAGES[reason], "questions_left": left}

    @staticmethod
    def _failed(exc: Exception, question: str) -> tuple[int, dict[str, Any]]:
        if isinstance(exc, NoStories):
            log.error("No stories to answer from: %s", exc)
            return 503, {"error": "no_stories", "message": "The chat has no stories yet."}
        if isinstance(exc, (InvalidAnswer, SpendCapReached)):
            log.warning(json.dumps({"question": question, "status": "failed", "error": str(exc)}))
        else:
            log.exception("Answering failed")
        return 502, {
            "error": "answer_failed",
            "message": "The chat could not answer this question, and it does not count. "
            "Try again, or ask it another way.",
        }


_service: Service | None = None


def _bedrock_client() -> Any:
    import boto3
    from botocore.config import Config as BotoConfig

    from ask.bedrock import REGION

    # A visitor waits: CloudFront gives up after 60 seconds.
    return boto3.client(
        "bedrock-runtime",
        region_name=REGION,
        config=BotoConfig(retries={"max_attempts": 2, "mode": "standard"}, read_timeout=45),
    )


def service() -> Service:
    """One per warm function: the index and the clients are reused between requests."""
    global _service
    if _service is None:
        from ingestion.settings import Settings

        config = Config.from_env()
        lake = Settings().lake
        client = _bedrock_client()
        _service = Service(
            config=config,
            limits=Limits(
                config.table,
                questions_per_visitor=config.questions_per_visitor,
                usd_per_day=config.usd_per_day,
                usd_per_month=config.usd_per_month,
                slots=config.slots,
            ),
            stories=IndexSource(lake),
            examples=ExampleSource(lake),
            new_bedrock=lambda max_usd: Bedrock(max_usd=max_usd, client=client),
        )
    return _service


def lambda_entry(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """A function URL request, or ``{"mode": "examples"}`` from the daily schedule."""
    if event.get("mode") == "examples":
        return refresh_examples()
    http = event["requestContext"]["http"]
    body = event.get("body") or ""
    raw = base64.b64decode(body) if event.get("isBase64Encoded") else body.encode()
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    status, payload = service().handle(
        http["method"],
        event.get("rawPath", "/"),
        headers.get("x-visitor-id"),
        raw,
        getattr(context, "aws_request_id", None) or secrets.token_hex(8),
    )
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(payload, ensure_ascii=False),
    }


def refresh_examples() -> dict[str, Any]:
    svc = service()
    index = svc.stories.get()
    bedrock = svc.new_bedrock(svc.config.examples_max_usd)
    examples = answer_examples(bedrock, svc.model, index, svc.stories.data_until)
    write_examples(svc.stories.lake, examples)
    summary = {"examples": len(examples["examples"]), "usd": round(bedrock.usd, 4)}
    log.info(json.dumps(summary))
    return summary
