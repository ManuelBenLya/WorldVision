"""What keeps the public chat cheap and the pipeline safe (ADR-0014), in one DynamoDB
table keyed by ``pk``, whose items expire through the ``expires`` attribute (TTL):

- ``visitor#<day>#<hash>``: the questions a visitor asked that UTC day. A visitor is the
  anonymous random id their browser keeps, hashed with the day's random ``salt#<day>``:
  the id itself is never stored, and a visitor's days cannot be linked. Not the IP
  address: behind carrier-grade NAT one visitor changes address from one connection to
  the next, and strangers share one;
- ``budget#<day>``: the dollars the day's answers spent. Each question reserves a fixed
  amount before it is answered and settles the actual cost after;
- ``slot#<n>``: the answers in progress. A question takes a free slot or waits for none:
  the account's Lambda concurrency is shared with the pipeline;
- ``conversation#<id>``: the turns of a conversation, so a follow-up is answered with
  what the visitor was told, not with what a browser claims.

Every change is one conditional write, so concurrent requests cannot pass a limit
together.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import secrets
import time
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

DAY_SECONDS = 86_400
VISITOR_KEEP_SECONDS = 2 * DAY_SECONDS
BUDGET_KEEP_SECONDS = 8 * DAY_SECONDS
CONVERSATION_KEEP_SECONDS = DAY_SECONDS
# A slot older than this was left by an answer that never finished (the function stops
# after 90 seconds).
SLOT_SECONDS = 120


class LimitReached(Exception):
    """``reason`` is what the visitor is told: ``visitor``, ``budget`` or ``busy``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def visitor_hash(salt: str, visitor_id: str) -> str:
    return hmac.new(salt.encode(), visitor_id.encode(), hashlib.sha256).hexdigest()[:32]


def _n(value: float | int) -> dict[str, str]:
    return {"N": str(Decimal(str(round(value, 6))))}


class Limits:
    def __init__(
        self,
        table: str,
        *,
        questions_per_visitor: int,
        usd_per_day: float,
        slots: int,
        client: Any = None,
        clock: Any = time.time,
    ) -> None:
        if client is None:
            import boto3

            client = boto3.client("dynamodb")
        self.table, self.client, self.clock = table, client, clock
        self.questions_per_visitor = questions_per_visitor
        self.usd_per_day = usd_per_day
        self.slots = slots
        self._salts: dict[date, str] = {}

    def today(self) -> date:
        return datetime.fromtimestamp(self.clock(), UTC).date()

    def _conditional(self, **request: Any) -> bool:
        try:
            self.client.update_item(TableName=self.table, **request)
            return True
        except self.client.exceptions.ConditionalCheckFailedException:
            return False

    # Questions per visitor.

    def visitor(self, visitor_id: str) -> str:
        """The visitor's key for today: the day and the browser's id hashed with its salt."""
        day = self.today()
        if day not in self._salts:
            key = {"pk": {"S": f"salt#{day}"}}
            # The day's first request draws it; any other keeps the stored one.
            with contextlib.suppress(self.client.exceptions.ConditionalCheckFailedException):
                self.client.put_item(
                    TableName=self.table,
                    Item={
                        **key,
                        "salt": {"S": secrets.token_hex(32)},
                        "expires": _n(int(self.clock()) + VISITOR_KEEP_SECONDS),
                    },
                    ConditionExpression="attribute_not_exists(pk)",
                )
            item = self.client.get_item(TableName=self.table, Key=key, ConsistentRead=True)
            self._salts = {day: item["Item"]["salt"]["S"]}
        return f"{day}#{visitor_hash(self._salts[day], visitor_id)}"

    def questions_left(self, visitor: str) -> int:
        item = self.client.get_item(
            TableName=self.table,
            Key={"pk": {"S": f"visitor#{visitor}"}},
            ConsistentRead=True,
        ).get("Item")
        asked = int(item["n"]["N"]) if item else 0
        return max(self.questions_per_visitor - asked, 0)

    def take_question(self, visitor: str) -> int:
        """Count one question; LimitReached("visitor") when the day's are used. Returns
        the questions left after this one."""
        try:
            item = self.client.update_item(
                TableName=self.table,
                Key={"pk": {"S": f"visitor#{visitor}"}},
                UpdateExpression="ADD n :one SET expires = :expires",
                ConditionExpression="attribute_not_exists(n) OR n < :max",
                ExpressionAttributeValues={
                    ":one": _n(1),
                    ":max": _n(self.questions_per_visitor),
                    ":expires": _n(int(self.clock()) + VISITOR_KEEP_SECONDS),
                },
                ReturnValues="UPDATED_NEW",
            )
        except self.client.exceptions.ConditionalCheckFailedException:
            raise LimitReached("visitor") from None
        return self.questions_per_visitor - int(item["Attributes"]["n"]["N"])

    def give_back_question(self, visitor: str) -> None:
        """The question was not answered: it does not count."""
        self._conditional(
            Key={"pk": {"S": f"visitor#{visitor}"}},
            UpdateExpression="ADD n :minus_one",
            ConditionExpression="n > :zero",
            ExpressionAttributeValues={":minus_one": _n(-1), ":zero": _n(0)},
        )

    # The day's budget.

    def spent_today(self) -> float:
        item = self.client.get_item(
            TableName=self.table,
            Key={"pk": {"S": f"budget#{self.today()}"}},
            ConsistentRead=True,
        ).get("Item")
        return float(item["usd"]["N"]) if item else 0.0

    def reserve(self, usd: float, day: date | None = None) -> date:
        """Reserve ``usd`` of the day's budget; LimitReached("budget") when it would pass
        the cap. Returns the day reserved on, which ``settle`` needs past midnight."""
        day = day or self.today()
        # The condition below lets the day's first reservation through whatever its size.
        if usd > self.usd_per_day or not self._conditional(
            Key={"pk": {"S": f"budget#{day}"}},
            UpdateExpression="ADD usd :usd SET expires = :expires",
            ConditionExpression="attribute_not_exists(usd) OR usd <= :room",
            ExpressionAttributeValues={
                ":usd": _n(usd),
                ":room": _n(self.usd_per_day - usd),
                ":expires": _n(int(self.clock()) + BUDGET_KEEP_SECONDS),
            },
        ):
            raise LimitReached("budget")
        return day

    def settle(self, day: date, reserved: float, spent: float) -> None:
        """Replace a reservation by what the answer cost."""
        if spent != reserved:
            self.client.update_item(
                TableName=self.table,
                Key={"pk": {"S": f"budget#{day}"}},
                UpdateExpression="ADD usd :delta",
                ExpressionAttributeValues={":delta": _n(spent - reserved)},
            )

    # Answers in progress.

    def take_slot(self, owner: str) -> int:
        """A free slot for one answer; LimitReached("busy") when all are taken."""
        now = int(self.clock())
        for slot in range(self.slots):
            try:
                self.client.put_item(
                    TableName=self.table,
                    Item={
                        "pk": {"S": f"slot#{slot}"},
                        "owner": {"S": owner},
                        "expires": _n(now + SLOT_SECONDS),
                    },
                    ConditionExpression="attribute_not_exists(pk) OR expires < :now",
                    ExpressionAttributeValues={":now": _n(now)},
                )
                return slot
            except self.client.exceptions.ConditionalCheckFailedException:
                continue
        raise LimitReached("busy")

    def free_slot(self, slot: int, owner: str) -> None:
        # Another answer may have taken it over after it went stale: then it is not ours.
        with contextlib.suppress(self.client.exceptions.ConditionalCheckFailedException):
            self.client.delete_item(
                TableName=self.table,
                Key={"pk": {"S": f"slot#{slot}"}},
                ConditionExpression="#owner = :owner",
                ExpressionAttributeNames={"#owner": "owner"},
                ExpressionAttributeValues={":owner": {"S": owner}},
            )

    # Conversations.

    def conversation(self, conversation_id: str) -> list[dict[str, Any]] | None:
        item = self.client.get_item(
            TableName=self.table,
            Key={"pk": {"S": f"conversation#{conversation_id}"}},
            ConsistentRead=True,
        ).get("Item")
        if not item or float(item["expires"]["N"]) < self.clock():
            return None
        return json.loads(item["turns"]["S"])

    def save_conversation(self, conversation_id: str, turns: list[dict[str, Any]]) -> None:
        self.client.put_item(
            TableName=self.table,
            Item={
                "pk": {"S": f"conversation#{conversation_id}"},
                "turns": {"S": json.dumps(turns, ensure_ascii=False)},
                "expires": _n(int(self.clock()) + CONVERSATION_KEEP_SECONDS),
            },
        )
