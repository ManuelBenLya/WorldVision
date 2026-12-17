# ADR-0013 · No LLM summaries of a country's week: they add what the headlines do not say

- **Status:** rejected
- **Date:** 2026-12-17
- **Builds on:** ADR-0005 (the instability index), ADR-0011 (each headline's type and
  place), ADR-0012 (stories grouped by event)

## Context

The index page ranks countries by how unusual their news is (ADR-0005). It does not say
what that news is. A short summary of each top country's week, written by an LLM from the
map's headlines, would. It would be the batch half of a RAG, where the retrieval is a
query:

- **Countries:** the 30 with the highest escalation on the index's latest day.
- **Two parts:**
  - the stories the LLM typed conflict or protest (ADR-0011);
  - the rest of the country's news.
- **Stories:** the best 25 of each part by importance, each with its headline and up to
  two other headlines about the same event (ADR-0012).
- **Summary:** gpt-oss-120b on Bedrock (flex tier) writes 1 to 3 sentences on the first
  part and 1 or 2 on the second.
  - Every sentence cites its stories by number.
  - A check refuses an answer whose format or citations are wrong, and the model gets
    one retry.

**The risk is a public page saying something the news did not.** So the test was set
before measuring:

- **Criterion:**
  - at least 95% of the sentences are fully supported by the headlines they cite;
  - no unsupported sentence in the summaries of the top 10 countries.
- **If it failed:** one adjustment of the prompt, then a measurement on an index day the
  tuning had not used. If that failed too, no summaries.

**How the sentences were labelled:**
- Each sentence was shown alone, with only the headlines it cites: not the country's other
  stories, not the model.
- Labels:
  - `supported`: every fact is in the cited headlines;
  - `partial`: one detail is not, such as a role, a number, a cause, or a planned event
    told as done;
  - `unsupported`: the sentence states something no cited headline says.
- Claude labelled every sentence, blind.
- A blind sample of 50 for the user was prepared, but not labelled: it could no longer
  change the outcome. To pass, 19 of the 25 `partial` labels would have had to be wrong.

## Measurements

| | Tuning | Measurement |
|---|---|---|
| Index days | 2026-12-15 and 2026-12-16 | 2026-12-14 |
| Prompt | first | adjusted (below) |
| Countries summarized | 60 of 60 | 30 of 30 |
| Sentences | 252 | 131 |
| Supported | 85.7% | **80.9%** |
| Partial | 13.9% | 19.1% |
| Unsupported | 0.4% (1, the 23rd country) | 0% |
| Cost per day | $0.012 | $0.025 |
| Criterion | fail | **fail** |

**The adjustment.** After the tuning failed:
- The prompt gained rules against each kind of fault seen:
  - give a range when headlines differ;
  - add no reactions, causes or links between stories;
  - keep planned events planned;
  - keep each fact with its own actor;
  - write names as the headline writes them, and write no dates.
- The check refuses a sentence that cites more than 3 stories.
- Reasoning effort went from low to medium.

The index's 7-day windows overlap, so the measurement day shares stories with the tuning
days, which favours the adjusted prompt. It still did worse.

**What went wrong**, in both rounds:
- **Links and reactions of its own.**
  - "prompting tributes";
  - EU sanctions tied to a factory blast, when the headline ties them to Russia.
- **Plans told as done.** "Shell's Bahamas entity to start paying taxes" became "began
  paying".
- **Facts that move to another actor or gain a role** when one sentence joins several
  stories:
  - Israel's new prime minister called "defence minister";
  - a man killed in New York called a "chef".
- **One story's headlines read as different people.** "Kallas said…, and the EU foreign
  policy chief said…" names the same person twice.
- **A meaning inverted.** North Korea calling denuclearisation its enemy became North Korea
  calling a meeting an enemy of denuclearisation.
- **Stories in the wrong country.** A story whose headline names no country keeps GDELT's
  place, which can be wrong:
  - the UAE's foreign ministry appeared in Nepal's week, and Pakistan's National Assembly
    in Nigeria's;
  - a summary tells such stories as local news, while a listed headline still shows its
    own country.

## Decision

- **No country summaries.** Nothing of them runs in the pipeline or reaches the web.
- **The index page keeps the list it already had.** Its "Why?" section shows the week's
  top stories of the country:
  - each headline as published, with its outlet and its link;
  - a "show on the map" link for each one.

  The map's top ten, filtered by country, does the same. Both show the news with nothing
  to invent.
- **The experiment stays in the repo**, so it can be run again:
  - the summarizer, its prompt and the measurement: `validation/summaries`
    (`python -m validation.summaries`);
  - the labelled sentences: `sentences_tuning.csv` and `sentences_measure.csv` in the same
    folder;
  - the dbt analysis `country_summary_inputs`, which is compiled, never built.

## Consequences

- ✅ No public text that says what the news did not.
- ✅ No running cost: the summaries would have cost about $1 a month.
- ✅ A criterion set before measuring, and kept when the result missed it.
- ⚠️ The index page explains a country with a list of headlines, not with prose: the reader
  does the summing up.
- ⚠️ One labeller. The labels are blind but not cross-checked: the user's sample
  (`sentences_measure_user.csv`) is ready if the result is revisited.
- ⚠️ A chat over the news, the other half of a RAG, would write from the same headlines
  and risk the same faults, with no fixed answers to measure in advance.
- **Revisit when:**
  - a model or a method reaches the criterion on a new index day. Run
    `python -m validation.summaries generate`, `sentences` and `score`, with the prompt's
    fingerprint test updated;
  - or stories without a country in their headline stop taking GDELT's place, so each
    country's input holds only its own news.
