# ADR-0015 · A tested violence risk score, from recorded deaths and not from the news

- **Status:** accepted (2026-12-27), local until the user publishes it
- **Builds on:** ADR-0005 (the instability index)

## Context

v1's scores compare a country's news with its own past. The backtest showed that they do not
follow violence: 46% of the flare-ups detected and 11% of the alerts right, with a
correlation of 0.08 with the month's deaths. The page said so, but it offered nothing that
had passed a test.

**First attempt: predicting flare-ups with the news.** A logistic regression on published
deaths, conflict in the news and political stability, with rules set beforehand
(`validation/index_v2/PROTOCOL.md`). In development (2021–2023) it detected 48% of the
flare-ups and 18% of its alerts were right, against the 60% and 25% required. The news added
nothing that could be told from chance. Its test years were not spent.

**What that attempt showed:** most of its wrong alerts were countries where violence went on
without doubling. Predicting a jump is hard; saying where deadly violence is likely is not.

## Decision

- **A fourth score, `violence_risk`:** the probability of at least 25 deaths in organised
  violence in a country this month or the next. v1's three scores do not change.
- **A formula of three terms:** the deaths UCDP has published for the last 3 and 12 months, and
  the World Bank's political stability. **No news.**
- **It is shown because it passed a test set beforehand** and run once on 2024 and 2025
  (`validation/violence_risk/PROTOCOL.md`, results in `RESULTS.md`).
- **The page states its limits:** it uses no news, changes once a month and seldom sees a new
  conflict coming.

## Results

| January 2024 to December 2025 | Violence risk | Required | Simple rule¹ | Baseline risk (v1)² |
|---|---|---|---|---|
| Marked country-months that are right | 90% | 80% | 93% | 84% |
| Violent country-months that are marked | 89% | 80% | 82% | 83% |
| Mean squared error | 0.0230 | below the rule's | 0.0328 | — |

¹ At least 25 deaths in the last published month. ² Marking the same number of countries.

- On February to October 2026, with provisional deaths, it does as well: 92% and 90%.
- **The gain over Baseline risk could be chance:** 6 points (95% interval: −3 to +17).
  What the score adds is a probability that can be read and checked, not a better ranking.
- **New violence:** of 44 cases in countries with fewer than 25 deaths in the 3 published
  months, it marked 1.

## On the page

- **The first list is where deadly violence is most likely**, by this score. The user asked for
  the page to open with who is worst now, which escalation does not say. Baseline risk leaves
  Ukraine out of its first 15, and half of the instability score is this week's news.
- **"Unusual this week" is the second list**, limited to countries with enough news about physical
  violence or a known violence risk ([rule](../index-methodology.md#what-the-page-lists)).

## Consequences

- One more table, `mart_country_violence_risk` (country × month, 24 months), served as
  `country_violence_risk`. The page offers the score only when the manifest lists the table,
  so the web app and the data can be deployed or rolled back in any order.
- The weights are dbt vars. `tests/test_violence_risk.py` checks that they are the formula
  that passed: changing them means fitting and testing again, on years not seen yet.
- **To go back to v1:** the tag `index-v1` marks the version without the score.
- 2024 and 2025 are spent: a later formula needs a test on later months.
