"""The chat's models on Bedrock, and a client that stops before a run spends too much."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from typing import Any

REGION = "eu-west-1"


@dataclass(frozen=True)
class ChatModel:
    model_id: str
    usd_in: float  # per million tokens, eu-west-1 standard tier (2026-12)
    usd_out: float
    temperature: bool = True  # Kimi refuses the field
    reasoning_effort: str | None = None  # gpt-oss only

    def cost(self, tokens_in: int, tokens_out: int) -> float:
        return (tokens_in * self.usd_in + tokens_out * self.usd_out) / 1e6


# The router is fixed: every answering model gets the same stories (PROTOCOL.md).
ROUTER = ChatModel("openai.gpt-oss-120b-1:0", 0.18, 0.70, reasoning_effort="medium")

# The answering candidates of the model test. Kimi K3.1 has no price of its own yet in
# the price list: K3's is used.
MODELS = {
    "gpt-oss-120b": ChatModel("openai.gpt-oss-120b-1:0", 0.18, 0.70, reasoning_effort="medium"),
    "qwen3-vl-235b": ChatModel("qwen.qwen3-vl-235b-a22b", 0.62, 3.12),
    "minimax-m2.5": ChatModel("minimax.minimax-m2.5", 0.36, 1.44),
    "nova-pro": ChatModel("eu.amazon.nova-pro-v1:0", 0.92, 3.68),
    "kimi-k3.1": ChatModel("global.moonshotai.kimi-k3.1", 3.30, 16.50, temperature=False),
}

# The chat's answering model: the only candidate that passed the model test (ADR-0014).
ANSWER_MODEL_KEY = "kimi-k3.1"
ANSWER_MODEL = MODELS[ANSWER_MODEL_KEY]
ANSWER_MODEL_NAME = "Kimi K3.1"

EMBEDDING_MODEL = "amazon.titan-embed-text-v2:0"
EMBEDDING_DIMENSIONS = 512  # as the story vectors (enrichment/story_groups.py)
EMBEDDING_USD_PER_MILLION = 0.02


class SpendCapReached(RuntimeError):
    pass


@dataclass(frozen=True)
class Reply:
    text: str
    tokens_in: int
    tokens_out: int
    usd: float
    seconds: float


class Bedrock:
    """Converse and Titan calls that add up their cost. The worst case of each call is
    reserved before it is made, so concurrent calls cannot pass ``max_usd`` together."""

    def __init__(self, *, max_usd: float, client: Any = None) -> None:
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "bedrock-runtime",
                region_name=REGION,
                config=Config(retries={"max_attempts": 3, "mode": "adaptive"}, read_timeout=120),
            )
        self.client, self.max_usd = client, max_usd
        self.usd = 0.0
        self.calls = 0
        self._lock = threading.Lock()

    def _reserve(self, worst: float) -> None:
        with self._lock:
            if self.usd + worst > self.max_usd:
                raise SpendCapReached(f"${self.usd:.4f} spent, cap ${self.max_usd:.2f}")
            self.usd += worst

    def _settle(self, worst: float, actual: float) -> None:
        with self._lock:
            self.usd += actual - worst
            self.calls += 1

    def converse(
        self, model: ChatModel, system: str, messages: list[dict[str, Any]], max_tokens: int
    ) -> Reply:
        chars = len(system) + sum(len(c["text"]) for m in messages for c in m["content"])
        worst = model.cost(chars // 2, max_tokens)
        self._reserve(worst)
        request: dict[str, Any] = {
            "modelId": model.model_id,
            "system": [{"text": system}],
            "messages": messages,
            "inferenceConfig": {"maxTokens": max_tokens},
        }
        if model.temperature:
            request["inferenceConfig"]["temperature"] = 0
        if model.reasoning_effort:
            request["additionalModelRequestFields"] = {"reasoning_effort": model.reasoning_effort}
        start = time.monotonic()
        try:
            response = self.client.converse(**request)
        except Exception:
            self._settle(worst, 0.0)
            raise
        usage = response["usage"]
        usd = model.cost(usage["inputTokens"], usage["outputTokens"])
        self._settle(worst, usd)
        text = "\n".join(
            block["text"] for block in response["output"]["message"]["content"] if "text" in block
        )
        return Reply(
            text, usage["inputTokens"], usage["outputTokens"], usd, time.monotonic() - start
        )

    def embed(self, text: str) -> list[float]:
        """Titan's unit vector for a search phrase, the size of the story vectors."""
        worst = len(text) * EMBEDDING_USD_PER_MILLION / 1e6
        self._reserve(worst)
        try:
            response = self.client.invoke_model(
                modelId=EMBEDDING_MODEL,
                body=json.dumps(
                    {"inputText": text, "dimensions": EMBEDDING_DIMENSIONS, "normalize": True}
                ),
            )
            body = json.loads(response["body"].read())
        except Exception:
            self._settle(worst, 0.0)
            raise
        self._settle(worst, body["inputTextTokenCount"] * EMBEDDING_USD_PER_MILLION / 1e6)
        return body["embedding"]
