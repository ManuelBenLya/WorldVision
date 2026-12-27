# Violence risk (index v2): how the formula is chosen and tested

Set on 2026-12-27, before any score of the test years was computed. What had been seen by
then: the v1 results of February to October 2026 (`docs/index-methodology.md`) and the
number of flare-ups per year from 2015, which come from UCDP alone.

## The question

**Violence risk** is the probability that a country has a flare-up of deadly violence this
month or the next. v1 compares a country's news with its own past and does not follow
violence: it stays as it is, next to this score.

- **Flare-up**, as in v1: a country-month with at least 25 deaths (UCDP `best`) and at
  least twice the mean of its 3 previous months. Events that start and end in different
  months are left out.
- **Target** of a day in month *m*: the country has a flare-up in *m* or *m + 1*.

## What the formula may use

Only what was known on the day:

- **Published deaths.** UCDP arrives about a month late, so a day in month *m* sees the
  deaths up to the end of month *m − 2*: the sum of the last 3 known months and of the
  last 12, as ln(1 + deaths).
- **Conflict in the news**, over the window that ends on the day, in incidents (v1's
  deduplication): the level, √share, and the change, √share minus √share of the 84 days
  before the window.
- **Fragility.** Minus the World Bank's Political Stability estimate, of the latest year
  not after the day's year minus 2: a later one was not published yet.

The formula is a logistic regression on those five terms, each standardized, with a ridge
penalty of 1 that is not tuned. It is fitted on every seventh day.

**Four candidates**, and no others: the news share is either all conflict (coercion and
armed violence, v1's) or armed violence alone, and the window is 7 or 28 days.

## Data

| Part | Months | Use |
|---|---|---|
| Development | January 2021 to November 2023 | Choose among the four candidates, fit |
| Test | January 2024 to December 2025 | One run, after the formula is committed |

- December 2023 is in neither: its target includes January 2024.
- February to October 2026 was seen with v1, so it is not a test. It is reported apart.
- **Choice:** the highest mean average precision when each development year is predicted
  from the other two, leaving out the months next to it. Within 0.01, the 7-day window
  and then all conflict win.
- **If the chosen formula misses the criterion in development**, the user is told before
  the test is spent.

## Test

As in v1's backtest, on the countries v1 scores (enough news and at least 14 such days in
the month). A country's score of the month is the mean of its days.

- **Alerts:** each month, the top 10% of the scored countries, rounded up. The same number
  for every method.
- **Detected:** a flare-up of a scored country with an alert in that month or the one
  before.
- **Right alert:** the country has a flare-up in that month or the next.

**Compared with:**

- v1's `escalation_score`;
- looking at UCDP alone: the countries ranked by their published deaths, of the last 3 or
  12 known months, whichever detects more flare-ups in development.

## Criterion

The score is published only if it meets all of these in the test:

- it detects at least 60% of the flare-ups;
- at least 25% of its alerts are right;
- it detects more flare-ups than each of the two methods above, and the 95% interval of
  each difference is above zero (2,000 bootstrap samples of countries).

**If it fails**, the app stays as it is and the result is documented. The formula is not
adjusted on the test years.

## Reported as well, without deciding

- The same formula without the news terms. If the news add nothing, the page must not say
  that they do.
- Flare-ups of countries with fewer than 25 deaths in the 12 known months (new violence)
  apart from the rest.
- Calibration: the predicted probability against the share that happened.
- Each test year alone, and the flare-ups of countries without a score.

## Known differences with the live app

The test uses UCDP's final release up to 2025. The app first receives the candidate
releases, which are revised later, so it may do somewhat worse.

## Result (2026-12-27): missed in development, the test was not run

Each development year predicted from the other two (4,978 country-months, 119 flare-ups):

| Method | Flare-ups detected | Right alerts | Average precision |
|---|---|---|---|
| All conflict, 7 days (chosen) | 57/119 = 48% | 92/514 = 18% | 0.20 |
| Armed violence, 7 days | 61/119 = 51% | 97/514 = 19% | 0.21 |
| All conflict, 28 days | 59/119 = 50% | 93/514 = 18% | 0.20 |
| Armed violence, 28 days | 61/119 = 51% | 93/514 = 18% | 0.20 |
| The chosen formula without news | 54/119 = 45% | 91/514 = 18% | 0.20 |
| v1's escalation | 53/119 = 45% | 56/514 = 11% | 0.10 |
| Published deaths, 12 months | 47/119 = 39% | 84/514 = 16% | 0.16 |
| Published deaths, 3 months | 43/119 = 36% | 75/514 = 15% | 0.14 |

The criterion asked for 60% and 25%. Resampling the countries, the chosen formula met both
in 0.1% of the samples, so the user decided not to spend the test on it.

- **It points at wars that go on.** 358 of its 422 wrong alerts were countries with at
  least 25 deaths that month or the next, but not twice their recent mean.
- **It does not see new violence:** 0 of the 11 flare-ups of countries with fewer than 25
  known deaths in 12 months.
- **The news add little.** Without them it detects 2.5 points fewer flare-ups (95%
  interval: 8 fewer to 3 more).

The next question, which this result suggested, has its own rules:
`validation/violence_risk/PROTOCOL.md`.
