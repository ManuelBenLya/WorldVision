# ADR-0008 · A map story takes a colour only when its headline and its actors agree

- **Status:** accepted
- **Date:** 2026-12-11
- **Amends:** ADR-0004 (map colours and default filters)

## Context

The map coloured each story by the CAMEO category of one event: the root event with the
most coverage in the story's representative article (ADR-0004). GDELT codes events in any
sentence of any article, company news, sport, weather and crime included. On the map, a
Dragon Ball episode recap was *coercion* (conflict colour), "Florence exhibition reunites a
prized triptych" *diplomacy* (cooperation colour) and "Meet the African penguins of Simon's
Town" a *threat*. On a labelled sample, **12% of the default map's coloured points had the right
colour** (results below).

Constraints: no paid models or APIs (free plan, ADR-0006); the same SQL on DuckDB and
Athena; the instability index and the dashboard keep the CAMEO categories, because the
index was validated with them (ADR-0005).

## Options, measured on a tuning day

Each rule classified the 294 labelled stories of 2026-12-03 (34 real events). This day
was used to choose and tune; it does not measure the result.

| Rule | Stories coloured | Colour right | Real events with their colour |
|---|---|---|---|
| Category of the primary event (before) | 235 | 11% | 25/34 |
| GKG themes vouch for the category | 153 | 13% | 20/34 |
| Event between political actors | 77 | 29% | 22/34 |
| Headline words vouch for the category | 66 | 33% | 22/34 |
| **Headline words and political actors** | **26** | **65%** | **17/34** |

- **GKG themes are rejected.** Themes come from keyword dictionaries run over the whole
  text: `ARMEDCONFLICT` tags a Dragon Ball episode guide, an actor's obituary and a Medici
  exhibition. Keeping the column would add about 40% to GKG bronze for 2 points of
  precision.
- **Actors** separate political events from the rest: real ones are between two countries
  (`CHN` → `PRK`, `GRC` → `ROU`) or involve an international organisation, while noise has
  a missing actor or generic ones without a country (`BUS`, `CVL`, `MED`, `GOV`).
- **The headline** says what the story is about, which no event field does.

The two signals fail in different stories, so requiring both multiplies precision.

## Decision

A story is coloured only when its representative article has an event that both signals
support (`int_map__articles`):

1. **Headline.** `ref_story_topics` lists 18 concrete topics, most specific first: *Air and
   missile strikes*, *Arrests and crackdowns*, *Strikes*, *Visits and summits*, and so on.
   - `ref_story_topic_words` holds the 275 words and phrases that name them.
   - `ref_story_topic_categories` holds the CAMEO categories each topic vouches for.
   - Headlines are matched in the `story_key` form (lowercase, `a-z0-9`, single spaces),
     whole words only, with `strpos`. Words are used rather than regular expressions for
     two reasons: both engines match them the same way, and DuckDB recompiles a regular
     expression on every row when the pattern comes from a column (100 s against 5 s
     for the model).
2. **Actors.** The event is between two different countries, between an international
   organisation and a country, or (violence and coercion only) has an armed group on
   either side: `MIL`, `REB`, `INS`, `SEP`, `UAF` or `RAD`. A protest only needs a
   protester that is not a business (otherwise "stocks rally" is a protest).

The best such event becomes the primary event. The story keeps its CAMEO category (and
so its colour), and its topic name labels it in the tooltip, the panel and the table.
Everything else is **`other_news`** ("Other news", grey, no topic), the only category
the map hides by default. It replaces statements and verbal tension, which no topic
vouches for. `is_corroborated` and `event_category_key` keep what the rule saw.
`mart_map_story_events`, the dashboard and the index are unchanged.

## Result on a held-out day

2026-12-02 was labelled after the rule was frozen. The default map is the top 750
coloured stories of 24 hours; the sample was drawn uniformly from the old and new maps
together.

| Default map, 2026-12-02 | Before | After |
|---|---|---|
| Points with the right colour | 12% (12/101, 95% CI 7-20%) | **61%** (67/110, 52-70%) |
| Conflict | 18% (6/34) | 61% (28/46) |
| Protest | 0/1 | 71% (10/14) |
| Cooperation | 9% (6/66) | 58% (29/50) |
| Right points on the map (estimate) | about 89 of 750 | **about 447 of 734** |

In a random sample of the day's 1,500 most important stories, the new rule colours 20 of
200 (half of them right). Before, it coloured 128 (10% right). Of the 21 real events in
that sample, 10 keep their colour, against 13 before.

After this measurement, the bare word *release* left the lexicon: it coloured music and
product releases as *Ceasefires and peace*. Its place went to prisoner and hostage words.
On the same sample the map then scores 64% (67/104, 95% CI 55-73%; cooperation 66%,
29/44; about 465 right points of 722). That figure is no longer held out, so the 61%
above is the reference.

## Consequences

- About five times as many correctly coloured points. The default map shows fewer
  points on quiet days. In the local window, 741 to 800 stories qualify per 24 hours on
  weekdays, so the 750 cap still binds, but only 389 to 511 at the weekend.
- **Recall drops a little.** A real event needs both signals. It is missed when:
  - the headline has no listed word ("tea chat with Kim");
  - GDELT coded the story's events in the wrong category;
  - an actor has no country code (`GOV`).
- **The remaining errors** are:
  - statements about wars ("Rubio warns Ukraine war could spill into NATO nations");
  - condemnations of attacks;
  - accidents that read like attacks;
  - crime whose actors carry a country code.

  A veto on speech verbs (warns, urges, condemns) is the next candidate. Measure it on a
  newly labelled day, not on these two.
- The lexicon is English, like GDELT's main feed (data-quality #12). The translation
  feeds would need their own words.
- **Labels.** `validation/story_labels.csv` holds the 686 labelled headlines, with the
  rubric in `validation/story_classification.py`. One annotator labelled them (an AI
  assistant, from the headline alone, blind to both classifications), so a second
  reading would strengthen the figures.
- **Reproducing.** `python -m validation.story_classification` recomputes the old rule in
  SQL and reproduces every figure above on a warehouse that holds those days (GDELT keeps
  every slot, so a backfill rebuilds it). After changing the seeds, measure again.
- **Headline fix (2026-12-12, data-quality #26).** Decoding numeric HTML entities
  regrouped some stories and changed their ids. On a warehouse ending 2026-12-09, with
  `--window-days 14`, the held-out day then scores 67% (62/93, 711 points), and the tuning
  day 62% (10/16).
- **Classifiers.** ADR-0009 compares headline classifiers against this rule on fresh
  days. An LLM gated by the same actor test wins, and the rule stays as its fallback.
