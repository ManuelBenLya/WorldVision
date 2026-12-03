# Instability index methodology (v1)

How the country instability index is computed and validated. The design decisions and
their reasons are in [ADR-0005](adr/0005-instability-index.md). All parameters are dbt
`vars` in `transform/dbt_project.yml`.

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

## Results

*Pending (Phase 2, milestone 6).*

## Limitations

- GDELT's main feed is English-language only (data-quality #12).
- CAMEO coding is automatic and noisy. Crime coded as "fight" (#9) is mitigated by
  comparing each country with itself, not solved.
- UCDP covers organized violence only and lags by about a month.
- Most countries have no UCDP events, so crossing the 25-death threshold is a step: the
  country jumps above all of those in the L<sub>lethal</sub> ranking.
- WGI is annual and revised retroactively.
- The weights are judgement-based.
- The index describes the present. It is **not a forecast**.
