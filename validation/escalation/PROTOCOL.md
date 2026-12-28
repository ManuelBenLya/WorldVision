# Is an unusual score an unusual week?

Written on 2026-12-28, before drawing the sample or reading any case.

## Question

The escalation score says how unusual a country's news is against its own previous 12 weeks.
It does not follow violence (docs/index-methodology.md), and nobody has checked what it does
claim: that something out of the ordinary happened in the countries it ranks first. If it
did, the score can stop being called experimental **as a measure of unusual news**. This test
says nothing about violence.

## Cases

A case is a country in a week: the news of 7 whole days (UTC). Four weeks that do not overlap,
the ones with headlines in the lake: those that end on 1, 8, 15 and 22 December 2026.

- **Eligible:** the countries the page can list as "Unusual this week", with its own rule: a
  score, and at least 50 articles about physical violence in the week or a violence risk of
  10% or more.
- **High:** the 15 highest escalation scores of each week, which is what the page shows.
- **Normal:** as many countries of the same week, drawn at random from the eligible ones below
  that week's median score.
- **Left out:** in the week that ends on 22 December, the 16 countries whose high scores of
  overlapping days the reader had already seen on the page (the 15 listed on 23 December, and
  Iceland).

## Reading

- **What is read:** the 8 most covered headlines of the articles GDELT places in the country, the
  5 most covered coded as conflict or coercion (CAMEO roots 15 to 20) and the 5 coded as protest
  (14), each with its number of outlets. Near-identical headlines are shown once. The same rule
  for every case.
- **How:** with `RUBRIC.md`, in random order, without the score, its pillars or the group. The
  key is in a file the reader does not open, and the labels are committed before it is used.
- **Reader:** Claude. `unclear` counts as not unusual.
- **Second reader:** gpt-oss-120b on Bedrock, with the same rubric and cases. It does not decide:
  its result and how often both agree are reported.
- **Format check:** 6 cases from the countries between the two groups, which are in neither.

## The score passes only if

1. at least **80%** of the high cases are unusual, and
2. the share among the normal cases is at least **30 points** lower, and the 95% interval of that
   difference, resampling countries, stays above **10 points**.

If it misses either, it stays experimental and the result is documented. The score, its
parameters and this file do not change after the labels, and the test is run once.

## Reported without deciding

- The share by week, and both criteria with the second reader's labels.
- How often the pillar the page names as the driver matches the kind of event read.

## Limits known beforehand

- The headlines and the score come from the same source: this checks that the score points at
  something real in the news, not that the news is complete.
- One reader, who knows the question and that half of the cases are high.
- Four weeks of one season, with Christmas close.
