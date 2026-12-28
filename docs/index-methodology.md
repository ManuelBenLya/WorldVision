# Methodology of the country scores

How the scores of the Violence risk page are computed and validated. Until December 2026 the
page was called Instability index, the name the decision records and the tables keep. The
design decisions and their reasons are in [ADR-0005](adr/0005-instability-index.md). All
parameters are dbt `vars` in `transform/dbt_project.yml`.

A fourth score, [violence risk](#violence-risk), is computed and tested apart: it uses no news.
Everything else in this document is about v1's three scores. The page shows two of them,
escalation and baseline risk: since December 2026 it leaves out `instability_score`, the average
of both, because nothing independent can test it. The column is still computed.

## Inputs

Per country *c* and publication day, from GDELT, after excluding backdated events and
events without an ISO-3 action country (the same filters as `agg_country_daily_events`),
and after collapsing duplicates into **incidents** (ADR-0005 §5):

| Symbol | Definition |
|---|---|
| *n* | All incidents |
| *k*<sub>conf</sub> | Incidents in the categories coercion and armed violence (CAMEO root codes 15–20) |
| *k*<sub>prot</sub> | Protest incidents (CAMEO root 14) |
| *g*, *t* | Goldstein scale and tone, averaged with article-count weights |

From UCDP and the World Bank:

| Symbol | Definition |
|---|---|
| *F* | Fatalities (UCDP `best` estimate) of events whose `date_start` falls in the window |
| *pop* | Population (`SP.POP.TOTL`), latest year not after the day; GeoNames population as fallback |
| *PV* | WGI Political Stability estimate (`GOV_WGI_PV.EST`, about −2.5 to +2.5), latest year not after the day |

## Escalation (change against the country's own past)

**Window.** For day *d*, *W(d)* is the 7 days *d−6 … d*, and *N(d)* = Σ *n* over *W(d)*.

**Signals.**

- *p*<sub>conf</sub>(d) = Σ *k*<sub>conf</sub> / *N(d)*
- *p*<sub>prot</sub>(d) = Σ *k*<sub>prot</sub> / *N(d)*
- *g(d)*, *t(d)*: article-weighted means over *W(d)*

**Baseline.** The 12 non-overlapping windows ending at *d−7, d−14, …, d−84*. μ and σ are
the mean and sample standard deviation of the signal over those windows. Only windows
that meet the coverage threshold count, and at least `baseline_min_windows` of them are
required.

**Anomaly** (z-score with a noise floor):

- For shares: z = (p − μ) / σ<sub>eff</sub>, where σ<sub>eff</sub> = max(σ, √(μ(1−μ)/N(d)), `rate_sigma_floor`).
  The binomial term stops a few events in a low-volume country from producing large z-scores.
- For sentiment: z<sub>sent</sub> = −½ (z<sub>g</sub> + z<sub>t</sub>), with
  σ<sub>eff</sub> = max(σ, `sentiment_sigma_floor`). The sign is negative because a falling
  Goldstein score or tone means deterioration.

**Pillars (0–100).** P = 100 · clip(z, 0, z<sub>max</sub>) / z<sub>max</sub>. Only movement
*above* normal counts: a calmer-than-usual week scores 0, never negative.

**Score.** `escalation_score` = 0.45 · P<sub>conf</sub> + 0.30 · P<sub>prot</sub> + 0.25 · P<sub>sent</sub>

## Baseline risk (level)

Both terms are percentile ranks across countries on the same day, so heavily skewed
distributions do not dominate:

- L<sub>lethal</sub> = percent_rank of ln(1 + 100,000 · F<sub>365</sub> / pop), where
  F<sub>365</sub> counts fatalities over the 365 days ending *d*. Countries with
  F<sub>365</sub> < 25 (`lethality_min_fatalities`, the UCDP conflict threshold) rank as if
  they had none, so L<sub>lethal</sub> = 0.
- L<sub>frag</sub> = percent_rank of −PV.

`baseline_risk` = 100 · (0.6 · L<sub>lethal</sub> + 0.4 · L<sub>frag</sub>). If one term is
missing, the weights are renormalized over the available one and the row is flagged.

## Outputs (`mart_country_instability`, grain: country × day)

| Column | Definition |
|---|---|
| `escalation_score` | Above |
| `baseline_risk` | Above |
| `instability_score` | 0.5 · escalation_score + 0.5 · baseline_risk |
| `score_delta` | instability_score(d) − instability_score(d−7) |
| `top_driver` | The escalation pillar with the largest weighted contribution, when escalation_score > 0 |
| `coverage_ok` | N(d) ≥ `min_window_events` and enough baseline windows. If false, escalation is null |

`instability_score` is null unless both `escalation_score` and `baseline_risk` exist.

The last row of each country is the **last complete day**. The daily build runs at 03:25 UTC, so the current day is left out until the next build ([data quality](data-quality.md) item 29).

`has_lethality` is false only when there is no UCDP data or no population. A country with
no UCDP events has *F* = 0, a known zero. Since percentile ranks ignore monotonic
transforms, ranking *F / pop* is the same as ranking the logarithm. WGI uses the latest year not after the day even if it was
published later, a small look-ahead to keep in mind in the backtest.

## Parameters (defaults)

| Var | Default | Meaning |
|---|---|---|
| `baseline_windows` | 12 | Previous 7-day windows in the baseline |
| `baseline_min_windows` | 8 | Minimum windows with coverage |
| `min_window_events` | 200 | Minimum incidents in the 7-day window |
| `z_max` | 3 | z-score that maps to 100 |
| `rate_sigma_floor` | 0.001 | Absolute floor for share σ (1 per 1,000) |
| `sentiment_sigma_floor` | 0.25 | Absolute floor for Goldstein/tone σ |
| Escalation weights | 0.45 / 0.30 / 0.25 | Conflict / protest / sentiment |
| Baseline-risk weights | 0.6 / 0.4 | Lethal violence / fragility |
| `lethality_min_fatalities` | 25 | Deaths in 365 days below which lethality is zero |
| Instability weights | 0.5 / 0.5 | Escalation / baseline risk |

## Validation protocol

The validation window is the GDELT history (from December 2025) that UCDP also covers
(up to its latest candidate month). The flare-up list and the episodes to check are taken
from UCDP **before** looking at the index, to avoid cherry-picking. Results are recorded
below even when they are poor.

1. **Convergent validity.** Spearman correlation, over country-months, between the monthly
   mean of the conflict pillar and UCDP fatalities per capita. The raw armed-violence share
   is reported as a reference.
2. **Detection.** A UCDP flare-up is a country-month with ≥ 25 fatalities and at least twice
   the mean of the previous 3 months. Measure the recall of `escalation_score` (country in
   the top decile in that month or the previous one), and the precision of the weekly
   top-10.
3. **Coverage bias.** The rank of the United States, the United Kingdom and India under raw
   counts compared with `escalation_score`. They should no longer lead by default.
4. **Sensitivity.** Shift each weight by ±0.1 and report Kendall's τ between the resulting
   country rankings and the default one.
5. **Known episodes.** For the largest UCDP flare-ups, check whether and when the index
   rose.

### Operational definitions

Fixed on 2026-12-03, before computing any validation result. The author had already seen
the index of some countries on a single day, so the test is not fully blind.

- **Period.** February to October 2026: the first month with scores to the last month
  UCDP covers.
- **Country-month.** Mean of the daily values with `coverage_ok`; months with fewer than
  14 such days are not scored.
- **UCDP monthly deaths.** `best` estimate by month of `date_start`. Events that start and
  end in different months are left out (data-quality #22).
- **Alert.** A scored country-month whose mean `escalation_score` is in the top 10 % of the
  scored countries of that month. A flare-up is detected if the country is alerted in that
  month or the previous one. Flare-ups of unscored countries are reported separately.
- **Weekly top-10.** Every seventh day from 2026-02-08. An entry is a hit if the country has
  a flare-up in that month or the next.
- **Chance level.** Recall and precision are shown next to the rate that picking scored
  countries at random would give.
- **Extra checks added before running.** Correlation of the conflict pillar with the
  *change* in deaths against the previous 3 months, and sensitivity to
  `lethality_min_fatalities` (0 and 100).

## Results

Run on 2026-12-03 with `make validate`.

**Verdict: the index removes the coverage bias and is stable to its weights, but it is not
a reliable detector of deadly violence.**

- **Convergence: failed.** The conflict pillar and the escalation score are essentially
  uncorrelated with UCDP deaths, both in level (0.06, 0.08) and in change (0.08, 0.09).
  The plain conflict share correlates with the level (0.52), and the raw armed-violence
  share slightly more (0.56): comparing a country with itself removes the level, as
  intended, but what is left does not track changes in deaths either.
- **Detection: partial.** 46 % of flare-ups had an alert in that month or the one before,
  against 19 % by chance.
- **Weekly ranking: failed.** 6 % of the weekly top-10 entries precede or match a flare-up,
  against 5 % by chance. "Destabilizing this week" must not be read as "violence is rising".
- **Coverage bias: solved.** The United States goes from 1st by volume to 82nd.
- **Sensitivity: robust** to the weights (tau ≥ 0.92). The 25-death threshold matters more
  (0.82 against no threshold).

**What was not tested.** UCDP records organized violence only, so the protest and sentiment
pillars have no ground truth. The sample is small: 35 scored flare-ups in nine months.

**No parameter was changed after seeing these results.** Tuning on the same nine months
would overfit; any new version needs data not used here (November 2026 onwards).

### 1. Convergent validity (Spearman, country-months)

| Signal | Deaths per capita | Same, violent countries only | Change in deaths |
|---|---|---|---|
| Conflict pillar | 0.06 | 0.11 | 0.08 |
| Escalation score | 0.08 | 0.06 | 0.09 |
| Conflict share (coercion + armed) | 0.52 | 0.51 | -0.04 |
| Raw armed-violence share (reference) | 0.56 | 0.59 | -0.05 |

n = 1183 country-months; violent countries: 304.

### 2. Detection of UCDP flare-ups

- Flare-ups: 38; in scored country-months: 35; in countries without a score: 3.
- **Recall: 16/35 = 46%** (chance: 19%).
- **Precision of the weekly top-10: 6%** (chance: 5%), 38 weeks.

### 3. Coverage bias (median weekly rank out of up to 147 countries)

| Country | By incidents | By conflict incidents | By escalation score |
|---|---|---|---|
| USA | 1 | 1 | 82 |
| GBR | 3 | 4 | 64 |
| IND | 3 | 4 | 66 |

### 4. Sensitivity (mean Kendall's tau against the default ranking)

| Change | tau |
|---|---|
| conflict_pillar weight -0.1 (escalation ranking) | 0.96 |
| conflict_pillar weight +0.1 (escalation ranking) | 0.96 |
| protest_pillar weight -0.1 (escalation ranking) | 0.94 |
| protest_pillar weight +0.1 (escalation ranking) | 0.94 |
| sentiment_pillar weight -0.1 (escalation ranking) | 0.96 |
| sentiment_pillar weight +0.1 (escalation ranking) | 0.96 |
| weight_escalation -0.1 (instability ranking) | 0.93 |
| weight_escalation +0.1 (instability ranking) | 0.92 |
| weight_lethality -0.1 (instability ranking) | 0.96 |
| weight_lethality +0.1 (instability ranking) | 0.96 |
| lethality_min_fatalities = 0 (instability ranking) | 0.82 |
| lethality_min_fatalities = 100 (instability ranking) | 0.94 |

### 5. The ten largest flare-ups

Mean escalation score and its percentile among scored countries.

| Country | Month | Deaths | Mean of previous 3 | Month before | Same month |
|---|---|---|---|---|---|
| Yemen | 2026-09 | 2,853 | 295 | 40 (p99) **alert** | 15 (p66) |
| Lebanon | 2026-03 | 871 | 21 | 20 (p77) | 49 (p96) **alert** |
| Lebanon | 2026-04 | 734 | 307 | 49 (p96) **alert** | 9 (p34) |
| Sudan | 2026-10 | 730 | 282 | 2 (p14) | 16 (p68) |
| Pakistan | 2026-07 | 662 | 315 | 23 (p87) | 39 (p93) **alert** |
| Yemen | 2026-08 | 646 | 98 | 23 (p62) | 40 (p99) **alert** |
| Mali | 2026-05 | 487 | 121 | — | — |
| Burkina Faso | 2026-02 | 466 | 194 | — | — |
| Afghanistan | 2026-03 | 390 | 56 | 22 (p83) | 22 (p73) |
| Colombia | 2026-06 | 283 | 129 | 25 (p92) **alert** | 8 (p34) |

## Does a high score mean an unusual week?

The backtest above is about violence. A second test, on 2026-12-28, asked what the score does
claim: that something out of the ordinary happened. One reader, an AI model (Claude), labelled
the headlines of 110 country-weeks without seeing the scores. They come from the four weeks that
end on 1, 8, 15 and 22 December 2026: the 15 countries the page would have ranked first (10 in
the last week, whose scores the reader had partly seen), and as many drawn from those with a
score below that week's median. The rules were committed first, and the test was run once.

**Failed.** 51 % of the high scores were unusual weeks (the test asked for 80 %), against 36 % of
the normal ones: 15 points more, with a 95 % interval from −5 to +35. A second reader, an LLM
with the same instructions, found many more weeks unusual but no clearer difference (87 % and
76 %). The score stays experimental and no parameter was changed. Rules, labels and results are
in `validation/escalation/`.

## What the page lists

- **Violence risk** (first): the 15 countries with the highest [violence risk](#violence-risk).
- **Unusual this week:** the 15 highest escalation scores among the countries with at least 50
  distinct articles about physical violence (CAMEO roots 18–20, `mart_country_violence_articles`)
  in the 7 days, or a violence risk of 10% or more. Each one shows the most covered story of the
  kind that drives its score.

Both lists can be narrowed to a continent, and the map moves there. With the second one the map
can also colour the countries by one pillar (conflict, protest or sentiment) instead of the
whole score; the list keeps its order. The first one leaves out the countries below 1% and says
how many they are.

The history follows the same choice: the average of each continent for the world, and five countries
for a continent. For the violence risk it goes by month and draws the countries whose risk changed
the most, because the highest ones stay flat near 100%; its heatmap keeps the
countries that reached 10% in some month. For escalation it goes by day, as before.

The scores do not change: the map and the table still show every country. The dots on the map are
the most covered conflict and protest stories of the last 24 hours, 3 days or 7 days; they do not
take part in the violence risk, whose map starts without them. The rule exists because a few odd stories are enough to raise the score of a country with little news. In the week to 26
December 2026 Iceland was second, and 25 of its 30 articles about violence were about two polar
bears shot by the police. The violence risk keeps
the countries at war that get little English-language news: in 43 weeks of 2026, the articles
alone left out a third of the country-weeks with 1,000 deaths a year or more, and both
conditions together 2%. The 50 articles are a judgement, not a tested figure.

## Limitations

- GDELT's main feed is English-language only (data-quality #12).
- CAMEO coding is automatic and noisy. Crime coded as "fight" (#9) is mitigated by
  comparing each country with itself, not solved.
- UCDP covers organized violence only and lags by about a month.
- Most countries have no UCDP events, so crossing the 25-death threshold is a step: the
  country jumps above all of those in the L<sub>lethal</sub> ranking.
- WGI is annual and revised retroactively.
- The weights are judgement-based.
- It does not reliably detect deadly violence (see Results), and a high score has not been shown
  to mean an unusual week.
- The index describes the present. It is **not a forecast**.

## Violence risk

The probability that at least 25 people die in organised violence in a country in month *m*
or *m + 1* ([ADR-0015](adr/0015-violence-risk.md)).

ln(p / (1 − p)) = −6.6009 + 0.5657 · ln(1 + D<sub>3</sub>) + 0.6692 · ln(1 + D<sub>12</sub>) − 0.6231 · PV

| Symbol | Definition |
|---|---|
| D<sub>3</sub>, D<sub>12</sub> | UCDP `best` deaths of the 3 and 12 months that end with *m − 2*, the last month published. Events that start and end in different months are left out |
| PV | WGI Political Stability estimate of the latest year not after the year of *m* minus 2 |

- **Table:** `mart_country_violence_risk`, country × month, the last 24 months. A month is
  scored once the deaths of two months before are published: if UCDP is late, the last month
  scored stays.
- **Past months are recomputed** with the deaths known today, which may differ from those
  first published.
- **Fitted** on January 2012 to November 2023, 207 countries (ridge logistic regression, not
  tuned).
- **Tested once** on 2024 and 2025: of the country-months at 50% or more, 90% had 25 deaths,
  and 89% of the ones that had them were at 50% or more. Rules and results are in
  `validation/violence_risk/`.
- **Limits:** it says where violence is likely to go on, not where it will start or grow. In
  the test it marked more of the violent country-months than Baseline risk (89% against 83%),
  a difference that could be chance.
