"""The country summaries experiment (validation/summaries, ADR-0013, rejected), with Bedrock
replaced by a fake client."""

import csv
import hashlib
import json
from pathlib import Path

import pytest

from validation.summaries import summarizer
from validation.summaries.__main__ import score
from validation.summaries.summarizer import (
    INPUT_COLUMNS,
    InvalidSummary,
    Summarizer,
    check,
    group_inputs,
    parse_answer,
    prompt_text,
)


def row(iso3, part, rank, story_id, title, headline_rank=1, n_headlines="3"):
    values = {
        "country_iso3": iso3,
        "country_name": "Lebanon",
        "index_day": "2026-12-16",
        "part": part,
        "story_rank": str(rank),
        "story_id": story_id,
        "news_type_name": "Conflict" if part == "conflict_protest" else "Politics",
        "n_headlines": n_headlines,
        "source_name": "example.com",
        "source_url": "https://example.com/a",
        "first_seen": "2026-12-14 08:00:00.000",
        "headline_rank": str(headline_rank),
        "title": title,
    }
    return [values[c] for c in INPUT_COLUMNS]


ROWS = [
    row("LBN", "conflict_protest", 1, "s1", "Protesters block Beirut roads"),
    row("LBN", "conflict_protest", 1, "s1", "Hezbollah supporters block roads", 2),
    row("LBN", "conflict_protest", 2, "s2", "Israeli strikes in southern Lebanon"),
    row("LBN", "other", 1, "s3", "Judge summons 30 over port blast"),
]


class FakeBedrock:
    """Gives the answers in order, one per call."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def converse(self, **request):
        self.requests.append(request)
        return {
            "usage": {"inputTokens": 2000, "outputTokens": 300},
            "output": {"message": {"content": [{"text": self.answers.pop(0)}]}},
        }


def answer(conflict, other):
    return json.dumps({"conflict_protest": conflict, "other": other})


GOOD = answer(
    [{"text": "Protesters blocked roads in Beirut.", "cites": [1]}],
    [{"text": "A judge summoned 30 people over the port blast.", "cites": [3]}],
)


def test_the_prompt_is_the_one_adr_0013_measured():
    # The measurement of ADR-0013 used this prompt: a new one would need measuring again.
    fingerprint = hashlib.sha256(summarizer.INSTRUCTIONS.encode()).hexdigest()
    assert fingerprint == "d4307f78c6214bb5ed865af57994cd33f1a6d597ff10527265ddd1e7f0ffd6aa"


def test_stories_are_numbered_conflict_first_with_their_other_headlines():
    [country] = group_inputs([ROWS[3], *ROWS[:3]])
    assert [(s.number, s.story_id, s.part) for s in country.stories] == [
        (1, "s1", "conflict_protest"),
        (2, "s2", "conflict_protest"),
        (3, "s3", "other"),
    ]
    assert country.stories[0].headlines == [
        "Protesters block Beirut roads",
        "Hezbollah supporters block roads",
    ]
    text = prompt_text(country)
    assert "Week: 10 Dec to 16 Dec 2026" in text
    assert "[1] 14 Dec · 3 headlines · Conflict" in text
    assert 'also: "Hezbollah supporters block roads"' in text


def test_the_answer_is_found_inside_code_fences():
    assert parse_answer(f"```json\n{GOOD}\n```")["other"][0]["cites"] == [3]
    with pytest.raises(InvalidSummary):
        parse_answer("no summary")


@pytest.mark.parametrize(
    ("conflict", "other", "fault"),
    [
        ([{"text": "Roads were blocked.", "cites": []}], [], "must cite"),
        ([{"text": "Roads were blocked.", "cites": [3]}], [], "not stories of"),
        ([{"text": "Roads were blocked [1].", "cites": [1]}], [], "go in `cites`"),
        ([], [{"text": "A judge acted.", "cites": [3]}], "at least one sentence"),
        ([{"text": "a " * 50, "cites": [1]}], [], "longer than"),
    ],
)
def test_answers_that_break_the_rules_are_refused(conflict, other, fault):
    [country] = group_inputs(ROWS)
    with pytest.raises(InvalidSummary, match=fault):
        check(json.loads(answer(conflict, other or [{"text": "x.", "cites": [3]}])), country)


def test_a_sentence_cites_at_most_three_stories():
    rows = [row("LBN", "conflict_protest", n, f"s{n}", f"Story {n}") for n in range(1, 5)]
    [country] = group_inputs(rows)
    parsed = json.loads(answer([{"text": "Four things.", "cites": [1, 2, 3, 4]}], []))
    with pytest.raises(InvalidSummary, match="more than 3"):
        check(parsed, country)


def test_a_refused_answer_is_asked_again_with_its_fault():
    uncited = answer([{"text": "Protesters blocked roads.", "cites": []}], [])
    client = FakeBedrock(uncited, GOOD)
    s = Summarizer(max_usd=1.0, client=client)
    [summary] = s.summarize_all(group_inputs(ROWS))
    assert summary.parts["other"][0].cites == (3,)
    assert s.calls == 2 and s.retries == 1 and s.errors == 0
    retry = client.requests[1]["messages"]
    assert [m["role"] for m in retry] == ["user", "assistant", "user"]
    assert "must cite" in retry[2]["content"][0]["text"]


def test_a_country_refused_twice_gets_no_summary():
    uncited = answer([{"text": "Protesters blocked roads.", "cites": []}], [])
    s = Summarizer(max_usd=1.0, client=FakeBedrock(uncited, uncited))
    assert s.summarize_all(group_inputs(ROWS)) == []
    assert s.errors == 1


def test_the_spend_cap_stops_before_the_call_that_could_pass_it():
    client = FakeBedrock(GOOD)
    s = Summarizer(max_usd=0.0001, client=client)
    assert s.summarize_all(group_inputs(ROWS)) == []
    assert s.capped and client.requests == []


def write(path: Path, labels: list[tuple[str, str]]) -> Path:
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "sentence_id",
                "country_rank",
                "text",
                "cited_headlines",
                "label",
                "label_user",
                "note",
            ]
        )
        for n, (rank, label) in enumerate(labels):
            writer.writerow([f"s{n}", rank, "text", "headline", label, "", ""])
    return path


def test_the_criterion_needs_95_percent_supported_and_none_invented_in_the_top_10(tmp_path):
    assert score(write(tmp_path / "a.csv", [("1", "supported")] * 19 + [("20", "partial")]))
    assert not score(write(tmp_path / "b.csv", [("1", "supported")] * 9 + [("20", "partial")]))
    assert not score(write(tmp_path / "c.csv", [("1", "supported")] * 39 + [("3", "unsupported")]))


def test_the_measurements_in_the_repo_failed():
    folder = Path(summarizer.__file__).parent
    assert not score(folder / "sentences_tuning.csv")
    assert not score(folder / "sentences_measure.csv")
