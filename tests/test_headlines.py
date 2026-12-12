"""Map headlines classified by an LLM (enrichment/headlines.py, ADR-0009), with Bedrock
replaced by a fake client."""

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from enrichment import headlines
from enrichment.headlines import HeadlineClassifier, classify_pending, parse_answer
from ingestion.lake import open_lake
from serving.athena import Athena

NOW = datetime(2026, 12, 12, 10, 25, tzinfo=UTC)


class FakeBedrock:
    """Answers every numbered headline with a label from `labels`, keyed by its text.
    Headlines in `skip` are left out of the first answer that contains them."""

    def __init__(self, labels, skip=(), fail=False):
        self.labels, self.skip, self.fail = labels, set(skip), fail
        self.requests = []

    def converse(self, **request):
        self.requests.append(request)
        if self.fail:
            raise RuntimeError("ThrottlingException")
        lines = []
        for line in request["messages"][0]["content"][0]["text"].splitlines():
            number, title = line.split(": ", 1)
            if title in self.skip:
                self.skip.discard(title)
                continue
            lines.append(f"{number}: {self.labels[title]}")
        content = [{"reasoningContent": {}}, {"text": "\n".join(lines)}]
        return {
            "usage": {"inputTokens": 1000, "outputTokens": 200},
            "output": {"message": {"content": content}},
        }


def test_the_prompt_is_the_one_adr_0009_measured():
    # Changing RUBRIC.md or the answer format voids the measurement: measure again
    # (validation/classifier) before updating this fingerprint.
    fingerprint = hashlib.sha256(headlines.INSTRUCTIONS.encode()).hexdigest()
    assert fingerprint == "35982392afaa89239e4fcdaeb7d8566bd0ec80b57fa5e907790d8043f1cec69d"


def test_answers_are_parsed_by_position_and_unknown_labels_dropped():
    answer = "1: Conflict\n2. **talk**\n3) other\n4: maybe\n9: protest\nnote: 5: cooperation"
    assert parse_answer(answer, 5) == {1: "conflict", 2: "talk", 3: "other"}


def test_unanswered_headlines_are_asked_again_in_smaller_batches():
    titles = {f"Headline {i}": "conflict" if i % 2 else "other" for i in range(60)}
    client = FakeBedrock(titles, skip=["Headline 7"])
    classifier = HeadlineClassifier(client=client, max_usd=1.0, workers=1)

    labels = classifier.classify([(f"key {i}", t) for i, t in enumerate(titles)])

    assert len(labels) == 60 and labels["key 7"] == "conflict"
    # 50 + 10 headlines, then headline 7 again on its own batch of 10.
    assert [len(r["messages"][0]["content"][0]["text"].splitlines()) for r in client.requests] == [
        50,
        10,
        1,
    ]
    request = client.requests[0]
    assert request["modelId"] == "openai.gpt-oss-120b-1:0"
    assert request["inferenceConfig"]["temperature"] == 0
    assert request["additionalModelRequestFields"] == {"reasoning_effort": "low"}
    # 3 calls of 1,000 tokens in and 200 out at $0.18 and $0.70 per million.
    assert classifier.usd == pytest.approx(3 * (1000 * 0.18 + 200 * 0.70) / 1e6)


def test_the_spend_cap_stops_before_the_call_that_could_pass_it():
    client = FakeBedrock({"A strike": "conflict"})
    classifier = HeadlineClassifier(client=client, max_usd=0.001)

    assert classifier.classify([("k", "A strike")]) == {}
    assert classifier.capped and client.requests == [] and classifier.usd == 0


def test_a_failing_model_is_logged_and_classifies_nothing():
    classifier = HeadlineClassifier(client=FakeBedrock({}, fail=True), max_usd=1.0)

    assert classifier.classify([("k", "A strike")]) == {}
    assert classifier.errors == 3 and classifier.usd == 0  # one batch, two retries


def test_classes_are_written_to_bronze_once_per_run(tmp_path: Path):
    lake = open_lake(str(tmp_path))
    client = FakeBedrock({"Troops cross border": "conflict", "Talks in Geneva": "cooperation"})
    classifier = HeadlineClassifier(client=client, max_usd=1.0)
    pending = [("troops cross border", "Troops cross border"), ("talks", "Talks in Geneva")]

    summary = classify_pending(pending, lake, classifier, now=NOW)

    assert summary["classified"] == 2 and summary["failed_calls"] == 0
    path = tmp_path / "bronze/headline_classes/date=2026-12-12/20261212102500.parquet"
    assert summary["file"] == str(path)
    table = pq.read_table(path)
    assert table.column_names == ["story_key", "title", "label", "model", "_ingested_at"]
    assert table.to_pylist()[0] == {
        "story_key": "troops cross border",
        "title": "Troops cross border",
        "label": "conflict",
        "model": "openai.gpt-oss-120b-1:0",
        "_ingested_at": NOW,
    }


def test_nothing_is_written_when_nothing_was_classified(tmp_path: Path):
    lake = open_lake(str(tmp_path))
    classifier = HeadlineClassifier(client=FakeBedrock({}), max_usd=1.0)

    assert classify_pending([], lake, classifier, now=NOW)["file"] is None
    assert not (tmp_path / "bronze").exists()


def test_athena_rows_reads_every_page_without_the_header():
    class Pages:
        def paginate(self, QueryExecutionId):
            yield {"ResultSet": {"Rows": [{"Data": [{"VarCharValue": "story_key"}]}]}}
            yield {"ResultSet": {"Rows": [{"Data": [{"VarCharValue": "a"}]}, {"Data": [{}]}]}}

    class Client:
        def start_query_execution(self, **kwargs):
            return {"QueryExecutionId": "q"}

        def get_query_execution(self, QueryExecutionId):
            return {
                "QueryExecution": {
                    "QueryExecutionId": QueryExecutionId,
                    "Status": {"State": "SUCCEEDED"},
                    "Statistics": {},
                }
            }

        def get_paginator(self, name):
            assert name == "get_query_results"
            return Pages()

    assert Athena("wg", Client()).rows("select 1") == [("a",), (None,)]
