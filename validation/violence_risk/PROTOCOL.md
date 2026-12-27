# Violence risk: how the score is tested

Set on 2026-12-27, before the score was computed for any month of 2024 or later. It follows
a formula that tried to predict flare-ups from the news and missed
(`validation/index_v2/PROTOCOL.md`).

## The question

**Violence risk** is the probability that at least 25 people die in organised violence in a
country this month or the next. It says where deadly violence is likely, closing the gap
left by UCDP's data, which arrive about a month late. It does not say whether violence will
grow, and it is not meant to foresee new conflicts.

- **Deaths:** UCDP's `best` estimate by month. Events that start and end in different months
  are left out, as in v1's backtest.
- **Target** of month *m*: at least 25 deaths in *m* or in *m + 1*.
- **Marked:** a country-month with a probability of 50% or more.
- **Countries:** every one with a World Bank stability estimate, in the news or not.

## The formula

One formula, with no candidates: a logistic regression on three standardized terms, with a
ridge penalty of 1 that is not tuned. It uses only what was known during month *m*:

- ln(1 + deaths) of the last 3 published months, *m − 4* to *m − 2*;
- ln(1 + deaths) of the last 12, *m − 13* to *m − 2*;
- fragility: minus the World Bank's Political Stability estimate of the latest year not
  after the month's year minus 2.

No news: in the earlier formula they added nothing that could be told from chance. The score
changes once a month.

It is fitted on January 2012 to November 2023. December 2023 is left out: its target includes
January 2024.

## What had been seen

The years to 2023, predicting each year from 2018 with the earlier ones: 86% of the marked
country-months were right, 88% of the violent ones were marked, and the widest gap between
the predicted and the observed share of a band was 10 points. **The criterion below was set
after seeing this**, so only the test counts. Of 2024 and 2025, only the number of flare-ups
per year (a different definition) had been seen.

## Test

January 2024 to December 2025, run once, with the formula and this code committed. December
2025 needs the deaths of January 2026, which come from a provisional release.

The score is published only if it meets all of these:

- at least 80% of the marked country-months are right;
- at least 80% of the country-months with the target are marked;
- in each band of predicted probability (0–5%, 5–20%, 20–50%, 50–80%, 80–100%) with 50
  country-months or more, the mean prediction is within 15 points of the share that happened;
- its mean squared error (Brier score) is lower than the simple rule's, with the 95% interval
  of the difference above zero (2,000 bootstrap samples of countries).

**The simple rule:** whether the last published month had at least 25 deaths. Its two
probabilities are how often the target happened in each case in the years of the fit.

**If it fails**, the app stays as it is and the result is documented. The formula is not
adjusted on the test years.

## Reported as well, without deciding

- v1's Baseline risk, marking the same number of countries each month. In 2021–2023 the
  score detected 87% and Baseline risk 79%, a difference that could be chance.
- Countries with fewer than 25 deaths in the 3 published months: whether the score marks
  the ones that turn violent. In 2018–2023 it marked 7 of 140.
- Each test year alone, and the countries it gets wrong most often.
- **February to October 2026 with provisional deaths**, the kind the app receives. The local
  releases are later revisions of what was first published, so this is only an approximation.

## Known differences with the live app

The test uses UCDP's final release, except for January 2026. The app first receives
provisional ones, which are revised later, so it may do somewhat worse.
