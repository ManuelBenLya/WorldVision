# ADR-0005 · Country instability index v1: sources and design

- **Status:** accepted
- **Date:** 2026-12-02

## Context

The project's business question is *which countries are destabilizing this week, and
why?* Phase 1 only produces daily event counts per country (`agg_country_daily_events`),
and raw GDELT counts measure **media coverage, not instability**:

- English-language outlets dominate the main feed (data-quality #12), so the United States,
  India and the United Kingdom lead almost every count.
- CAMEO "19 FIGHT" mixes crime and police violence with armed conflict (#9).
- A syndicated story produces several identical events (#8).

The roadmap planned Phase 2 as "ACLED/UCDP, World Bank, ReliefWeb + instability index".
Reviewing access in December 2026:

| Source | Access | Licence | Consequence |
|---|---|---|---|
| ACLED | myACLED account + OAuth; a generic email (Gmail) gets the *Open* tier | Restricts redistribution | Risky in a public repo and app |
| ReliefWeb | Requires a pre-approved `appname` (enforced since November 2025) | Open | Blocked until approved; data is text reports, not counts |
| UCDP | Free token (`x-ucdp-access-token` header, 5,000 requests/day) | CC BY 4.0 | Usable now |
| World Bank | Open API, no key | CC BY 4.0 | Usable now |

## Decisions

### 1. v1 sources: GDELT + UCDP + World Bank. ACLED and ReliefWeb move to v1.1

| Source | Cadence | Role in the index |
|---|---|---|
| GDELT Events (existing) | 15 min | Escalation signals: conflict, unrest, sentiment |
| UCDP GED + GED Candidate | Annual final release + monthly candidate releases | Lethal violence level, and ground truth for validation |
| World Bank: `SP.POP.TOTL` | Annual | Per-capita normalization |
| World Bank: `GOV_WGI_PV.EST` (WGI Political Stability and Absence of Violence) | Annual | Structural fragility |

Rejected alternatives:

- **GDELT only**: fastest, but nothing to validate the index against, and coverage bias
  could only be mitigated.
- **All roadmap sources now**: about three times the effort, blocked on external approvals,
  and ACLED's licence conflicts with publishing the data.

Both deferred sources plug into the same connector pattern later without redesign.

### 2. Two questions, two scores

"Destabilizing this week" is about **change**; "how unstable is it" is about **level**.
One number mixing both hides each: a country in chronic war at its usual intensity and a
stable country with a sudden protest wave would look alike. So the index reports:

- `escalation_score` (0–100): this week against the country's own recent past (GDELT).
  The "destabilizing this week" ranking uses it.
- `baseline_risk` (0–100): lethal violence and structural fragility (UCDP, World Bank).
- `instability_score` (0–100): a weighted combination of the two, for the choropleth.

### 3. Grain: country × day, each row a trailing 7-day window

Each row summarizes the 7 days ending that day, rather than an ISO week:

- "This week" is always the last 7 days of data. Like the map window, it is anchored on the
  latest `date_added`, not on wall-clock time, and it refreshes every 15 minutes.
- History is stable: once a day is complete, its window never changes.
- One model serves the current ranking, the trend charts and the backtest.

### 4. Ratios against the country's own baseline

Signals are **shares of the country's own events** (for example, conflict events per 1,000
events). They are compared with the **same country's** previous 12 weeks, expressed as a
z-score. Coverage volume cancels out twice: in the ratio, and in comparing a country only
with itself. The noise floor is the binomial standard error of the share, so low-volume
countries do not produce alerts from a handful of events. Countries below a minimum weekly
volume get no escalation score.

### 5. Deduplicate before counting

The index counts **incidents**, not rows. An incident is the fingerprint
`(event_code, actor1_code, actor2_code, action location, action country, publication day)`.
This refines the proposal in data-quality #8 by adding the location, so two protests in
different cities on the same day stay separate. It is an intermediate model; `fct_events`
is untouched, so no full refresh is needed.

### 6. ISO-3 is the join key across sources

- GDELT FIPS 10-4 codes go through the existing `int_fips_to_iso3`.
- World Bank already uses ISO-3; regional aggregates are excluded.
- UCDP uses Gleditsch-Ward numbers: a manual seed `ref_gw_to_iso3.csv` maps them, and a
  warning test flags unmapped codes, mirroring `assert_action_fips_mapped`.

### 7. UCDP releases and lag

The trailing 12 months need three kinds of release:

- the final GED (26.1, events up to 2025);
- the quarterly candidate release (26.01.26.09, January–September 2026);
- monthly candidate releases (26.0.10 onwards).

Staging keeps one row per event id with precedence **final > quarterly > monthly**,
because candidate events can be revised. UCDP arrives about one month late, so it feeds
the *level* and the validation, never "this week".

### 8. Transparent weights, validated rather than learned

Weights and thresholds live in dbt `vars`. The first version uses judgement-based weights,
which a backtest against UCDP and a sensitivity analysis then check (see
`docs/index-methodology.md`). Learning the weights would overfit one year of data, so it is
deferred to v2.

### 9. Engine portability

Window and date logic whose syntax differs between engines goes into dispatch macros, as
in Phase 1, so the Phase 3 cloud target (Athena, ADR-0006) only needs `athena__` implementations.

### Amendment (2026-12-03): public download files instead of the API

The token had not arrived, and it only gates the API: the same releases are public files at
`ucdp.uu.se/downloads`. `ingestion/ucdp.py` downloads those, finding the newest versions on
that page, so new monthly releases need no code change. The risk is that the page or the
file names change; the connector then fails loudly. The API can replace it later without
touching the models.

## Consequences

- ✅ Answers the business question with a score that is comparable across countries
  regardless of how much media coverage they get.
- ✅ Checked against an independent, human-coded source (UCDP).
- ✅ The new connectors reuse the ingestion engine (`ingestion/http.py`, atomic writes,
  source-faithful bronze).
- ✅ CC BY licences allow publishing the aggregates.
- ⚠️ Escalation measures change, not severity: a country in chronic conflict can score 0.
  The app always shows it next to `baseline_risk`.
- ⚠️ The English-language bias of the GDELT feed remains (#12). Ratios mitigate it but do
  not remove it.
- ⚠️ UCDP only covers organized violence and arrives about a month late. WGI is annual.
- ⚠️ v1 weights are judgement. Their effect is measured, not optimized.
- ⚠️ One year of event history makes the DuckDB warehouse several times larger.
