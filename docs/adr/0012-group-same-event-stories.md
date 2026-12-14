# ADR-0012 · Stories about the same event are one point, grouped by headline vectors

- **Status:** accepted
- **Date:** 2026-12-14
- **Builds on:** ADR-0004 (a map point is a story), ADR-0011 (each headline's type and place)

## Context

A map story is the set of articles that share a normalized headline (`story_key`). That
groups syndication: one wire story reprinted by many outlets. But most outlets write their
own headline, and each headline is a story of its own:

- **The map repeats events.** On 2026-12-12, 4 of the map's 6 most important stories were
  the same car bomb in Kyiv. Of the 750 most important stories of the next 24 hours:
  - "Trump will host new Israeli PM Eisenkot in Florida" had 11 headlines;
  - Pope Leo XIV's first cardinals had 10;
  - the cyberattack Britain blamed on Russia and Israel's October 7 inquiry had 8 each.
- **Repeats are about one point in six** among those 750 stories.
- **Importance is split.** Each headline carries only its own outlets, so an event many
  outlets covered under different headlines ranks below an event one wire story covered.

## Decision

- **Each headline becomes a vector.** Titan Text Embeddings v2 on Bedrock, 512 dimensions,
  unit length (`enrichment/story_groups.py`).
  - Cosine similarity of two headlines is the dot product of their vectors.
- **A story joins a group, once.** Stories are taken in the order they first appeared.
  Each joins the group of its most similar story of the 48 hours around it when both of
  these hold:
  - the two headlines are at least **0.60** alike;
  - the story is at least **0.45** alike to the group's first story.
- **Otherwise the story starts a group**, keyed by its own `story_key`.
- **Why the second threshold:** without it, a chain of similar headlines drifts. A story
  can be like the previous one and unlike where the group began. The anchor also ends a
  group 48 hours after its first story, so an anniversary does not join the event.
- **Where it runs:** in the transform Lambda, between the two dbt passes, after the
  headline labels (ADR-0011).
  - `int_map__group_pending` lists the stories with a headline and no group, newest first.
  - The run embeds at most 2,000 of them, at 9 requests a second. The account's quota is
    600 a minute.
- **What the run writes:** one Parquet per run in `bronze/story_groups/`: the group, the
  similarity, the time it was first seen, and the vector.
  - Later runs compare their stories with these vectors. They read 3 days of files, one at
    a time, keeping only the stories within 48 hours of the batch.
  - Like the labels, a group is written once and never recomputed.
- **In dbt:**
  - `int_map__story_groups` gives every story its `map_key`: the group's key, or its own.
  - `mart_map_stories` and `mart_map_story_events` group by that key:
    - one point per event;
    - coverage summed over every headline;
    - the representative article (image, then coverage) chosen across the group.
  - The point takes the type and place of the representative article's headline.
  - `n_stories` counts the headlines a point stands for.
  - `mart_map_story_headlines` lists the others.
  - A title that is not a headline (`no_headline`) stays apart, and so does any story in a
    group such a title started: the map leaves those titles out.
- **In the web app:**
  - the tooltip and the story lists say "+N related headlines";
  - the panel lists them under "Related headlines", each linked to its article;
  - they come from a new serving table, `story_headlines`, in the same 64 shards as the
    details.
- **Rollback:** var `group_stories: false` draws every story apart and stops the grouping.
- **No vector database.** The vectors live in the lake. The comparison is one matrix
  product over at most a few tens of thousands of vectors per story; pgvector would add a
  server for nothing.

## How it was measured

Pairs of headlines were labelled blind, without their similarity:
- **same event;**
- **related:** the same story from another angle, such as another city's vigil, a
  reaction, or another day of a visit;
- **different.**

The labeller was Claude, as in ADR-0009 and ADR-0011
(`validation/story_groups.py`, `validation/story_pairs_gold.csv`).

**The thresholds were chosen on 2026-12-12/13.** The sample was 4,000 of the 19,575
titled stories of those 48 hours: the 2,000 most important and 2,000 at random.
- For each story, its nearest neighbour was paired with it.
- 27 pairs were drawn from each 0.05 band of similarity from 0.40.
- Each band is weighted by how many such pairs it holds.

| Joins pairs from | Same event | Related | Different | Same-event pairs joined |
|---|---|---|---|---|
| 0.50 | 75% | 18% | 7.0% | 95% |
| 0.55 | 82% | 14% | 3.8% | 89% |
| **0.60** | **87%** | **10%** | **3.2%** | **81%** |
| 0.65 | 90% | 7% | 3.1% | 70% |
| 0.70 | 93% | 4% | 3.0% | 60% |

- **Below 0.60** the related and different pairs grow fast.
- **Above it** each step loses about a tenth of the repeats and gains almost no precision.
- **The wrong pairs at 0.60 and above are recurring local events,** such as two towns'
  "Shop with a Cop" or two Poppy Appeal records, and two stages of one trip.
- **The panel calls the list "related headlines",** which fits the related pairs too.

**Single-linkage drifted.** Joining the most similar story's group with no other
condition made a group of 54 headlines around the Serbian factory blast. Some members
were 0.20 alike to its first story ("Serbia holds national mourning for victims").

On the same sample:

| Rule | Fewer points | Biggest groups | Members < 0.40 to the first story |
|---|---|---|---|
| Single linkage | 16.4% | 54, 38, 31 | 34 |
| **Anchor at 0.45** | **15.6%** | **45, 26, 17** | **0** |
| Anchor at 0.50 | 15.4% | 39, 22, 17 | 0 |
| Group centroid 0.60 | 16.0% | 44, 30, 21 | 13 |

**The check ran on another day, 2026-12-14.** The rule ran over 1,800 stories of the day,
the most important and a random share, and removed 13% of the points. Up to 3 members of
each group were then labelled against the group's first story, 90 pairs in all:
- 87 were the same event;
- 3 were related: different commemorations of the Bondi attack's anniversary;
- none was different.

## Consequences

- **Cost:**
  - About 10,000 titled stories a day, about 17 tokens each, at $0.02 per million tokens:
    about $0.10 a month.
  - The first runs group the 7-day window (about 112,000 stories, $0.04), newest first.
    The default 24-hour map is grouped within hours, the whole window in about 4 days.
  - The measurement cost under $0.01.
- **Time:**
  - A steady hourly run embeds about 700 stories: about 80 seconds more.
  - A run with a full backlog takes about 4 minutes more.
  - The daily build, about 8 minutes, stays within the Lambda's 15.
- **Memory:** the vectors a run compares with fit in tens of MB. A synthetic backlog three
  times the real one peaked at 250 MB more, within the transform's 1 GB.
- **Groups are permanent.** A wrong merge stays until the story leaves the window.
  Changing the model, the vector size or the thresholds voids the measurement above.
- **A grouped story's own link goes away.** Its point now has the id of its group's first
  story.
  - New stories are grouped within the hour they appear, before any export.
  - Links to stories grouped during the first backlog show "no longer on the map".
- **The vectors stay in the lake.** A later step (H3: country summaries) can reuse them.
- **Only one annotator,** an LLM, labelled the pairs.
