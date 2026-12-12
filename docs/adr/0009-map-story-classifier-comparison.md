# ADR-0009 · An LLM, not a word list, should read map headlines

- **Status:** accepted; integrated on 2026-12-12 (see the amendment at the end);
  superseded by ADR-0011 for what the model answers and where a story goes
- **Date:** 2026-12-12
- **Builds on:** ADR-0008 (story colours from headline and actors)

## Context

ADR-0008 colours a story only when its headline names a topic from a word list and one of
its events is between political actors: 61% of the default map's coloured points had the
right colour on a held-out day, up from 12%. The remaining errors come from the word
list:

- statements about a war ("Newsom criticized over response to chef's killing") take the
  war's colour;
- crime and business news with a listed word ("Samsung nears $15b deal") are coloured;
- a word can name the wrong topic ("missile launch days after Kim's state *visit*").

The question was whether a model reads headlines better than the list, at what cost, and
whether it can run in both pipelines.

## How the candidates were compared

- **Same gate for every candidate.** Each candidate replaces only the headline half of the
  rule. It labels a headline conflict, protest, cooperation, talk or other, and the story
  keeps that colour only if one of its events of that colour is between political actors
  (the actor test of ADR-0008).
- **A fresh day, sampled blind.** Candidates were tuned on Claude's labels of 2026-12-03
  (dev) and checked on 2026-12-02 (test). Each round was then measured on a day that no
  candidate or setting had seen:
  - every candidate predicted that day's stories first;
  - 120 stories were drawn uniformly from the union of the candidates' default maps (the
    top 750 coloured stories of 24 hours), so each map's share is a uniform sample of
    that map;
  - 80 were drawn from the day's 1,500 most important stories;
  - the headlines were labelled blind, shuffled, with no prediction shown, using
    `enrichment/RUBRIC.md`.
- **Criterion, written before the labels:**
  - A candidate replaces the rule only if its map has at least the rule's precision
    **and** more right points.
  - On a tie, the simplest option wins.
  - An LLM called at run time must beat the best small model by at least 5 points of
    precision, because it adds a paid API to every run.

## Round 1 · 2026-12-09

The small models were trained on the 686 labels of the dev and test days, or distilled
from 5,000 headlines labelled by Nova Micro ($0.02).

| Default map, 2026-12-09 | Points | Colour right (95% CI) | Right points |
|---|---|---|---|
| Rule (ADR-0008) | 730 | 61% (50-71%) | ~444 |
| Embeddings (bge-small) + logistic regression, Nova labels | 747 | 71% (59-80%) | ~527 |
| Nova Micro at run time | 694 | 68% (57-78%) | ~475 |
| Zero-shot NLI (deberta-v3-base) | 738 | 60% (49-70%) | ~441 |

- **Zero-shot NLI is rejected.** It is no better than the rule and takes about 1.3 s of
  CPU per headline, hours a day in Lambda.
- **The embeddings won narrowly.** In the sample they coloured the same 48 right stories
  as the rule, with fewer wrong ones; the paired bootstrap of the precision gain ran from
  −2 to +22 points. The ceiling was the teacher: Nova Micro alone had the right colour
  for only 39-52% of the stories it coloured on the dev and test days.
- **The predictions of this round were lost** with the scratch folder they lived in. The
  experiment code now lives in `validation/classifier/`.

## Round 2 · a stronger teacher, measured on 2026-12-10

- **Teachers.** Five models on Bedrock in eu-west-1 labelled the dev and test headlines.
  - Claude was left out on purpose. The account has no Marketplace agreement for it, and
    Claude labelled the gold sets: a Claude teacher would grade its own homework.
  - gpt-oss-120b was chosen. On dev it agreed with Claude's labels on 80% of the
    headlines, Nova Pro on 81% and Nova 2 Lite on 78%. Within 3 points the cheapest
    wins, and gpt-oss was the cheapest.
  - On test, gated by actors, it had the right colour for 83% of the stories it coloured
    (Nova Pro: 71%).
  - It labelled 30,000 stories of seven training days: every story with an event between
    political actors, plus others. That gave 935 protest examples, against 116 in round 1.
- **Students.**
  - Three variants of bge-small: the frozen embedding with logistic regression; the same
    plus the story's own signals (lexicon colours, actor colours, CAMEO root codes, quad
    classes); and the whole encoder fine-tuned (34 minutes on 8 CPU cores).
  - On dev, the fine-tuned one gave the most real events their colour without falling
    below the rule's precision: 20 of 35 at 65%, against the rule's 16 at 64%.

| Default map, 2026-12-10 | Points | Colour right (95% CI) | Right points |
|---|---|---|---|
| Rule (ADR-0008) | 734 | 49% (38-59%) | ~358 |
| Fine-tuned bge-small, gpt-oss labels | 667 | 59% (48-70%) | ~397 |
| **gpt-oss-120b at run time** | 615 | **75% (63-84%)** | **~461** |

| Paired bootstrap against the rule | Precision | Right points |
|---|---|---|
| Fine-tuned bge-small | +11 (0 to +21) | +39 (−35 to +112) |
| gpt-oss-120b | **+26 (+14 to +38)** | **+103 (+21 to +182)** |

The biggest gain is in conflict: 86% of gpt-oss's red points are right (19/22), against
34% (14/41) for the rule. The rule scored lower on this day than on 12-09 (49% against
61%): days differ, which is why each round needs a fresh one.

## Decision

- **gpt-oss-120b, gated by actors, is the next classifier of the map's headlines.**
  - It passes the criterion against the rule, and beats the student by 16 points.
  - On 2026-12-10 it cost $0.022 per 1,000 headlines. Only stories with an event between
    political actors need it, about 2,500 a day, so the cost is about $0.07 a day (~$2 a
    month).
- **The rule stays until the integration ships, and remains the fallback.** It runs in
  every engine and needs no network. The integration is planned separately:
  - classify only new stories;
  - keep the class per story key in the lake;
  - fall back to the rule when Bedrock fails;
  - add a switch to go back.
- **Rejected:**
  - zero-shot NLI (too slow, no better than the rule);
  - Nova Micro at run time (round 1, beaten);
  - a Claude teacher (circular evaluation).
- **The fine-tuned student is the offline option.** It beats the rule but by an uncertain
  margin. It is what the local pipeline could run without Bedrock.

## Consequences

- **A paid API enters the pipeline.** It costs cents a day on the free plan's credits, and
  becomes a real cost when the plan ends (2027-04-07). The answers can vary between runs
  even at temperature 0, so each story's class must be stored, not recomputed.
- **The local and cloud maps will differ** unless the local pipeline also calls Bedrock.
- **Only one annotator** (Claude, blind, from the headline alone) labelled both gold days.
  It is a different family from the winning model, but it is an LLM: a human reading of
  the stories where the candidates disagree would strengthen the result. Each map was
  judged on 64 to 82 stories.
- **The experiment cost $0.77 of Bedrock in total** ($0.02 in round 1, $0.75 in round 2;
  cap $5).
- **Reproducing.** `validation/classifier/` (the `nlp` extra; commands in its
  `__init__.py`) rebuilds every round-2 figure from the warehouse.
  - Outputs go to `~/.cache/worldvision-bakeoff/work/`.
  - `validation/story_labels_gold.csv` holds both gold days. Its `sample` column says
    which draw each story came from; it is empty for 12-09, whose design was lost.
  - The 12-09 labels predate the headline fix (data-quality #26). Some of their titles
    carry HTML entities, and some stories have new ids since.

## Amendment (2026-12-12): integrated in the pipeline

- **Where.** The hourly and daily transformations in Lambda run dbt in two passes.
  - Between them, `enrichment/headlines.py` sends the stories of
    `int_map__classify_pending` to gpt-oss-120b, newest first: those with a headline, an
    event between political actors and no class yet.
  - The prompt is the one measured here, and a test pins its fingerprint.
  - The answers go to `bronze/headline_classes/`, one file per run, and are never asked
    again.
- **How the class is applied.** `mart_map_stories` applies it through
  `int_map__article_candidates`. That model holds, for each article and colour, its best
  event of that colour between political actors (the actor test of ADR-0008, now the
  `political_actors` macro). The class keeps its colour only if the representative
  article has such an event, and that event becomes the primary one.
- **Fallback and switch.**
  - A story not classified yet keeps the word list's colour.
  - `colour_source` in the mart says which classifier read the headline.
  - The dbt var `story_classifier: rule` turns the classes and the classification off
    without a new image.
- **Limits per run.** At most 3,000 stories and $0.25. A separate AWS Budget alerts on
  Bedrock spend above $4 a month. A Bedrock failure is logged and the run goes on.
- **Expected cost.** About 3,800 stories a day need a class, including country-level
  ones: about $0.08 a day. The first run in AWS has the whole 7-day window to classify
  (about $0.5, drained over a few hours).
- **Locally**, the DuckDB pipeline uses the word list unless
  `worldvision headlines classify` is run with AWS credentials, followed by
  `dbt run -s mart_map_stories+`.
- **Still to measure:** the precision of the production map on a freshly labelled day,
  against the 75% measured here.
