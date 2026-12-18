# ADR-0011 · The LLM reads each map headline for its news type and its place

- **Status:** accepted
- **Date:** 2026-12-12
- **Supersedes:** ADR-0009 for what the model answers and where a story goes (its comparison
  of classifiers stands)
- **Builds on:** ADR-0008 (the actor test), ADR-0009 (gpt-oss-120b on Bedrock)

## Context

The first integration of ADR-0009 (H1) asked gpt-oss-120b for one of five colour classes,
for the stories with an event between political actors. Testing the deployed map showed
four problems:

- **Most news was hidden.** The map hid everything outside conflict, protest and
  cooperation ("Other news"). In Spain, 26 of 619 stories of a week were shown.
- **"Other news" said nothing.** A grey dot could be sport, a trial or a budget.
- **Stories sat in the wrong country.** A story's point was its article's primary GDELT
  event, and GDELT codes events in any sentence.
  - "Sweden voted left. So why does the far right still hold the keys?" had 8 events in
    Andalusia and 1 in Sweden, so it sat in Andalusia.
  - The Kyiv car bomb sat in Moscow.
  - On a labelled sample, GDELT's event is in the headline's country for 82-83% of the
    stories that name one.
- **Some titles are not headlines.** GDELT takes the page's HTML title. Some outlets use
  their own name there, so unrelated articles share one story: "Targeted News Service"
  grouped 228 articles. With 228 articles, its importance put it near the top, and its
  detail panel showed one article that had nothing to do with the title.

Some stories are not about any country (world markets, the climate), and GDELT's place
for them is arbitrary.

## Decision

- **The model answers a type and a place for every titled story,** in one call of 50
  headlines: `"<n>: <type> | <place>"` (prompt `enrichment/RUBRIC.md`).
  - **Types** (`ref_news_types`):
    - three coloured: conflict, protest, cooperation;
    - grey and named: politics, economy, crime_justice, disasters, health,
      science_tech, environment, sport, culture, society, other;
    - `no_headline`: the title is an outlet's or a page's name, a date, a list, a court
      case title or a fragment. The serving views leave these out.
  - **Place:**
    - an ISO-3 code;
    - `global` when the story happens nowhere in particular;
    - `none` when the headline does not say where.
- **The point** (`geo_source` in `mart_map_stories`):
  1. `event`: the representative article's best event in that country (a city before a
     region before the country, then coverage);
  2. `country`: else that country's point, the coordinate GDELT uses for country-level
     events (`int_map__country_points`);
  3. `gdelt`: for `none`, GDELT's primary event as before (for a local story GDELT
     usually finds the city);
  4. `global`: no point. The web lists the story but does not draw it.
- **The colour needs the actor test (ADR-0008).** A coloured type colours the point
  (`map_colour`) only when the representative article has an event of that colour between
  political actors.
  - Otherwise the story keeps its type, in grey: "Conflict (unconfirmed)".
  - The model also calls statements about a war "conflict", and meetings and company deals
    "cooperation". The measurements below show the test removes more wrong colours than
    right ones.
- **Every type is shown by default.** Grey points are smaller and drawn under the coloured
  ones. A "News types" filter replaces the CAMEO category filter, and the CAMEO categories
  stay in the detail panel.
- **Model:** gpt-oss-120b on Bedrock's flex tier, which costs half the on-demand price.
- **Unchanged:**
  - a story is labelled once and its label is kept;
  - a story not labelled yet keeps the word list's colour and GDELT's place;
  - `story_classifier: rule` turns everything off.

## How it was measured

- **Data.** Two days (`validation/classifier/news_types.py`):
  - **2026-12-11 (dev):** the prompt was revised on this day (v2, v3, v4);
  - **2026-12-08 (test):** a fresh day, labelled once with the final setup.
- **Sample.** On each day:
  - 250 stories drawn at random from the 1,500 most important;
  - about 150 drawn from the union of the candidates' coloured maps.
- **Labels.** Claude labelled the headlines blind, from the headline alone, with the
  rubric. As in ADR-0009, Claude never labelled for a model.
  - Gold: `validation/story_types_gold.csv`, 795 stories.
  - Label each headline with its type and country (`global` and `none` apart).
  - The 12-11 labels predate the `no_headline` type. Ten titles that match its definition
    were relabelled afterwards.
- **Candidates** (eu-west-1):
  - gpt-oss-120b and gpt-oss-20b, both flex;
  - Nova Micro and Nova Lite.

**Round 3 on 2026-12-11, first prompt (v2):**

| Candidate | Type right | Country right* | $ per 1,000 |
|---|---|---|---|
| GDELT's primary event | — | 83% | — |
| **gpt-oss-120b flex** | 68% | **91%** | 0.015 |
| gpt-oss-20b flex | 70% | 80% | 0.007 |
| Nova Lite | 62% | 79% | 0.0045 |
| Nova Micro | 54% (1,034 unanswered) | 64% | 0.0045 |

\* Of the 199 sampled stories whose headline names a country.

- **Nova is out:** it is 6-15 points behind on type.
- **The two gpt-oss models tie on type.** The 120b places stories better by 11 points,
  more than the 3-point margin of ADR-0009's criterion, so it wins. Placing stories
  right was the most visible failure.
- **The colour was too generous.** Prompt v3 added the place `global`, the `no_headline`
  type and limits to each coloured type. Prompt v4 required an act reported by the
  headline, and grey when in doubt. v4 improved the colour, and kept type (70%) and
  country (91%).

**The final setup** (v4, gpt-oss-120b). The coloured dots are those that are right; the
coloured stories are those found with their colour.

| Random 250 of the top 1,500 | 12-11 dots | 12-11 stories | 12-08 dots | 12-08 stories |
|---|---|---|---|---|
| Word list (ADR-0008) | 61% | 29% | 50% | 41% |
| Model, actor test on every colour | **83%** | 39% | **59%** | 37% |
| Model, actor test on cooperation only | 77% | 53% | 44% | 56% |
| Model, no actor test | 62% | 66% | 44% | 78% |

| 12-08 (fresh day) | Result |
|---|---|
| Type right (14 types) | 64% (58-70%) |
| Country right, headline names one | **92%** against GDELT's 82% |
| Coloured map (750 most important coloured points) | actor test 58%, word list 42% |
| Cost | $0.016 per 1,000 headlines, 33 s per 1,000 at 4 calls at a time |

- **The place is the clear gain.** It holds on the fresh day.
- **Without the actor test, colour precision falls on the fresh day,** to 44%. The prompt
  revisions that helped on 12-11 did not carry over. With the test, precision is the best
  of the options on both days, and an unconfirmed story is still shown with its type.
- **Type errors are mostly between neighbours:** crime_justice or society read as
  politics, economy read as cooperation. A different labeller would disagree on some of
  them.
- **`global` is rarely answered:** 1 of the 9 global stories of 12-08. Those stories fall
  back to GDELT's place, as before.

## Consequences

- **Cost.** About 19,000 titled stories a day, at $0.016 per 1,000:
  - about $0.30 a day (~$9 a month), against ~$2.5 for H1;
  - the first run in AWS has the 7-day window to label, ~113,000 stories (about $1.8). The
    hourly cap (5,000 stories, $0.30) spreads it over about a day.
- **Budgets.** The monthly AWS budget goes to $18 and the Bedrock budget to $12. The free
  plan's credits cover this until 2027-04-07.
- **Each prompt change voids the measurement.** A test pins the prompt's fingerprint.
- **Schema.** The labels live in a new bronze table, `headline_labels` (type, place). The
  old `headline_classes` files are no longer read.
- **Not measured after the deployment.** A blind check of the production map on a freshly
  labelled day was planned; the milestone was closed on 2026-12-14 after testing the
  deployed map by hand, without it.
- **Only one annotator,** an LLM, labelled both days, as in ADR-0009.
- **The experiment cost $1.79 of Bedrock** (round 3, cap $3).

## Amendment: two colour views (2026-12-12)

With every type shown, the deployed map was about 95% grey: only 5.5% of a day's stories
have a confirmed conflict, protest or cooperation colour. More colours at once do not fit:
on the globe's ocean and land, no 4- or 5-colour subset of the palette passes
`validate_palette.js --mode dark --pairs all`.
- Next to the current three, yellow sits too close to orange (ΔE 9.8 with normal vision),
  violet to blue, and magenta to aqua for colour-blind readers.
- The trio yellow / violet / magenta passes on its own: worst pair ΔE 14.6 for colour-blind
  readers, 20.1 with normal vision.

The map therefore gets a "Colour by" switch with two views of three colours plus grey,
sharing no hue:
- **Topics**, the default: politics, economy, culture. These are among the most frequent
  types; politics alone is a third of the labelled stories. The list is fixed, so a colour
  follows its type and not its rank in a window.
- **Events**: conflict, protests, cooperation, confirmed by the story's events as above.

The cost is that a confirmed conflict is grey in the default view: the Events view is one
click away and kept in the URL (`?colour=events`).

Later the same day the Topics view became a choice of the reader: a "Coloured types"
selector, with All and None, picks which types get colour (`?coloured=`; politics, economy
and culture by default). Each type keeps a fixed mark whatever else is selected. The
palette has eight hues for thirteen types, and the dataviz rule forbids generating more:
the eight most frequent types are filled dots in the eight hues, the five least frequent
(science and technology, health, disasters, environment, sport) are rings of a hue already
used by an unrelated type. Past three colours on screen some pairs look alike, and the
legend says so; hovering a dot names its type.

## Amendment: a country's point on land (2026-12-16)

The `country` point was GDELT's coordinate for country-level events, a centroid. For the
United Kingdom it is in the Irish Sea, and 1,632 of a week's UK stories were drawn around
it. The point is now Natural Earth's label point, which sits inside the country's main
landmass (`ref_country_label_points`); GDELT's remains for the few countries without one
or whose label point falls between their islands (New Zealand, Trinidad and Tobago).
Details in [data-quality.md](../data-quality.md), item 28.

## Amendment: the city the headline names (2026-12-18)

A story about Malaga's free taxis was drawn on Spain's country point. GDELT had placed the
article's only event in Los Pobres, Venezuela (the words "los pobres" in its text), and
its GKG locations did not include Malaga. The model then answered Spain, which has no
event of the article. About 28% of the map's points stood at a country's point.

**Decision.** The model also answers where in the country the story happens, in the same
call (prompt v5: `type | place | city | region`, a "Where in the country" section after
the place). dbt looks the names up (`int_map__headline_places`):

- **Gazetteer.** GeoNames' `cities1000` (about 172,000 places of 1,000 people or more,
  CC BY 4.0) is a monthly slow source in bronze (`geonames_cities`). Natural Earth's
  first-level regions (1:10m, v5.1.2) give each state or province a label point, in the
  generated seed `ref_region_label_points` (4,577 regions). Names are compared by a key
  without case, accents or punctuation (`place_key`), the same on both engines.
- **Lookup.** Only in the country the model named. Several cities with the name: the one
  nearest the region the model gave, else the most populous. No city found: the region's
  label point. A "city" that is the name of a region is that region, unless a city of
  100,000 people or more has the name (Louisiana is the state, New York the city).
- **Precedence** (`geo_source`): the headline's city (`headline`), then the article's best
  event in the country, unless that event is less precise than a city and the headline
  names a region (`headline` again), then the country's point. The panel says the place
  was named in the headline.

**Measured places.** 250 stories drawn at random from the 14,959 titled stories of the
map window of 2026-12-17 (`validation/headline_places.py`). Claude labelled each headline
blind, from the headline alone: the place it names below the country, a radius around it
(a city's size, a region's), or none (`validation/headline_places_gold.csv`). As in the
rest of this ADR, Claude never labelled for a model. 103 headlines name a place below
the country (67 a city, 36 a region); 147 name only a country or nothing.

| Point within the gold radius | Today | With the headline's place |
|---|---|---|
| Headline names a place (103) | 60% | **77%** (+16.5 points, 95% CI +8.7 to +25.2) |
| ... a city (67) | 49% | 73% |
| ... a region (36) | 81% | 83% |

- 74 of the 250 stories get a headline point; 81% of those points are within the radius.
  Only 2 are stories whose headline names no place.
- Two rules were added after reading this sample's errors, so the result is optimistic:
  a region name Natural Earth also lists under another region (Lancashire, among
  Blackpool's names) goes to the region it names, and the region-named "city" rule above.
- The misses are mostly what a headline cannot settle or the gazetteer lacks: towns that
  share a name across states (Lansing, Urbana; the model gives no state), counties
  (Kanawha County, Polk County; not in `cities1000`, so the state's point), districts and
  institutions (Ghatkopar in Mumbai, Tsinghua in Beijing), and places missing from the
  list (Kaikoura).

**Types and countries did not hold by themselves.** A first version of the prompt, which
added the city and region to the answer without separating them from the place, lowered
the country right from 91% to 88% on 2026-12-11: the model answered "none" for more
countries. v5 asks for the city and region last and says they never change the type or
the place. Against v4, on the stories whose headline names a country (199 and 202) and
the random 250 for type:

| | 2026-12-11 (dev) | 2026-12-08 (fresh day) |
|---|---|---|
| Type right | 70% → 67% (−2.4, CI −6.0 to +1.2) | 64% → 64% (−0.8, CI −4.8 to +3.2) |
| Country right | 91% → 90% | 92% → 93% |
| Coloured dots right (actor test) | 83% → 83% | 59% → 67% |
| $ per 1,000 headlines | 0.0157 → 0.0196 | 0.0161 → 0.0199 |

The types that changed are mostly between neighbours (society, politics, culture, other);
the one pattern is economy read as cooperation (6 stories over both days), which the
actor test keeps grey. The 2.4-point drop on 2026-12-11 is within the model's own
variation: v4 run again on that day scored 66% on type (−3.2 against its first run,
CI −6.8 to +0.4) and 90% on country. 2026-12-11 is also the day v4 was revised on.

**Consequences.**
- Cost: about 25% more per headline, about $2 a month. Labelling took 47-55 s per 1,000
  headlines, but so did v4 run again the same day (52 s): the time follows Bedrock's
  load more than the prompt.
- Labels already written keep no city or region (they are never recomputed), so stories
  labelled before this change keep their place until they leave the map window.
- The prompt's fingerprint changes: this table is the measurement it stands on.
- Experiment cost: $1.4 of Bedrock.
- Not done: the outlet's own place as a hint (a local paper settles which Urbana),
  counties in the gazetteer. Each changes the prompt or the lookup and needs measuring.
