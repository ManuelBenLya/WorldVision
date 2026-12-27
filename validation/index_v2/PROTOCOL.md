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
