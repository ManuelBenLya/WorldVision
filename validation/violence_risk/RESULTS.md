# Violence risk: results

## Test, 2024-01 to 2025-12

Formula of commit 3dcf80d. Rules: PROTOCOL.md.

- at least 80% of the marked are right: yes
- at least 80% of the violent are marked: yes
- every band within 15 points: yes
- smaller error than the simple rule: yes
- **PASS**

4968 country-months, 686 with the target (14%).

| Method | Marked that are right | Violent that are marked | Mean squared error |
|---|---|---|---|
| Violence risk | 608/675 = 90% | 608/686 = 89% | 0.0230 |
| Simple rule | 562/607 = 93% | 562/686 = 82% | 0.0328 |

The simple rule's error is 0.0098 higher (95% interval: 0.0051 to 0.0150).

| Predicted | Country-months | Mean predicted | Happened |
|---|---|---|---|
| 0 to 5% | 3972 | 0% | 0% |
| 5 to 20% | 169 | 11% | 15% |
| 20 to 50% | 152 | 33% | 26% |
| 50 to 80% | 182 | 68% | 76% |
| 80 to 100% | 493 | 94% | 95% |

## Reported without deciding

On the 4968 country-months with a Baseline risk, marking the same number:

| Method | Marked that are right | Violent that are marked |
|---|---|---|
| Violence risk | 608/675 = 90% | 608/686 = 89% |
| Baseline risk (v1) | 569/675 = 84% | 569/686 = 83% |

Difference in the violent that are marked: +6 points (95% interval: -3 to +17).

| Part | Marked that are right | Violent that are marked |
|---|---|---|
| 2024 | 300/325 = 92% | 300/346 = 87% |
| 2025 | 308/350 = 88% | 308/340 = 91% |

Countries with fewer than 25 deaths in the 3 published months: 44 turned violent and 1 of them were marked.
Marked and not violent, in months: AFG 12, IRQ 10, TCD 8, IRN 6, CAF 5, SSD 4, MOZ 4, ECU 3.
Violent and not marked, in months: SSD 8, ECU 8, IRN 7, PNG 6, TCD 6, BEN 6, GHA 4, IDN 4.

## February to October 2026, with provisional deaths

The kind of data the app receives. It does not decide.

1863 country-months, 271 with the target (15%).

| Method | Marked that are right | Violent that are marked | Mean squared error |
|---|---|---|---|
| Violence risk | 245/265 = 92% | 245/271 = 90% | 0.0201 |
| Simple rule | 226/242 = 93% | 226/271 = 83% | 0.0317 |

The simple rule's error is 0.0116 higher (95% interval: 0.0043 to 0.0201).

| Predicted | Country-months | Mean predicted | Happened |
|---|---|---|---|
| 0 to 5% | 1459 | 0% | 0% |
| 5 to 20% | 79 | 12% | 1% |
| 20 to 50% | 60 | 32% | 32% |
| 50 to 80% | 79 | 69% | 77% |
| 80 to 100% | 186 | 95% | 99% |

| Part | Marked that are right | Violent that are marked |
|---|---|---|
| 2026 | 245/265 = 92% | 245/271 = 90% |

Countries with fewer than 25 deaths in the 3 published months: 12 turned violent and 1 of them were marked.
Marked and not violent, in months: IRQ 4, CAF 4, MOZ 3, IND 3, TCD 3, TZA 1, AFG 1, LBN 1.
Violent and not marked, in months: ZAF 8, LKA 4, SAU 3, IRQ 2, PHL 2, TCD 2, IDN 2, IND 2.
