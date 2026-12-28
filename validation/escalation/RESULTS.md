# Result: the score did not pass

Run once on 2026-12-28, with the rules of `PROTOCOL.md` (commit a0c9f99) and the labels committed
before opening the key (commit a80fb0a). 110 cases: 55 high and 55 normal.

| | High | Normal | Difference (95% interval) | At least 80% high | Difference of 30, interval above 10 |
|---|---|---|---|---|---|
| **First reader, decides** | 51% (28/55) | 36% (20/55) | +15 points (−5 to +35) | no | no |
| Second reader, gpt-oss-120b | 87% (48/55) | 76% (42/55) | +11 points (−3 to +25) | yes | no |

Escalation stays experimental, also as a measure of unusual news. Nothing in its formula was
changed.

| Week that ends on | High, unusual | Normal, unusual |
|---|---|---|
| 1 December | 9/15 | 7/15 |
| 8 December | 8/15 | 4/15 |
| 15 December | 6/15 | 5/15 |
| 22 December | 5/10 | 4/10 |

The driver the page names matched the kind of event in 11 of the 28 high cases that were unusual.

## What the misses look like

Read after the result, so these are explanations to test, not findings:

- **Unusual weeks with a score near 0.** Pakistan in the week Afghanistan bombed it, Israel in the
  week it killed Hamas's military chief, and the general killed by a car bomb in Kyiv (Russia).
  Their news is already full of conflict, so one more event does not raise the share. 11 of the 20
  normal cases that were unusual scored 0.
- **High scores without an event.** New Zealand scored 67 and 52 in weeks of courts and local news.
  A small rise in the share of articles coded as conflict is enough when the usual share is small.
- **Events the score is not made to see:** an earthquake, a factory explosion, a gas tanker fire.

## Limits

- **The two readers agreed in 68 of 110 cases** (62%, when chance alone would give 46%): "out of
  the ordinary" depends on the reader. The first said yes to 44% of the cases and the second to 82%.
  Neither found a clear difference between the groups, which is what the test needed.
- One reader decides, an AI model (Claude), which also wrote the rules. No person has checked the
  labels.
- `key.csv` and `labels_second.csv` were added after the result, so that it can be checked.
- With 55 cases per group, a real difference of up to about 35 points cannot be ruled out.
