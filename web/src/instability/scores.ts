/**
 * What each score of the instability index means, shown under the charts that draw it.
 * Keep in step with docs/index-methodology.md.
 */
export const SCORE_NOTES = {
  escalation_score:
    'How unusual the country’s news was over the 7 days, compared with its own previous 12 weeks: the conflict (45%), protest (30%) and sentiment (25%) pillars combined. 0 is a normal week for that country and 100 is far above its normal. Each country is compared with itself, so a quiet country can score high and a country at war can score 0 when this week looks like the previous ones. It does not measure violence, and it is experimental: in a blind test in December 2026, 51% of the countries it ranked first had something out of the ordinary in their headlines, against 36% of those with a normal score, a difference that could be chance.',
  conflict_pillar:
    'How far the share of the country’s news events that are coercion or armed violence (threats, assaults, fighting: CAMEO codes 15–20) rose above its own normal over the 7 days. 0 means at or below normal; 100 means three standard deviations above it or more.',
  protest_pillar:
    'How far the share of the country’s news events that are protests (demonstrations, strikes, blockades, riots: CAMEO code 14) rose above its own normal over the 7 days. 0 means at or below normal; 100 means three standard deviations above it or more.',
  sentiment_pillar:
    'How far the coverage turned more negative than the country’s normal over the 7 days: the tone of the articles and the Goldstein scale, which rates events from hostile (−10) to cooperative (+10). Only a worsening counts: 0 means as usual or better.',
  baseline_risk:
    'The structural level of risk, not this week’s change: deaths in organised violence per inhabitant over the past 12 months (UCDP, 60%) and the World Bank’s political stability estimate (40%), each ranked against every country. 0 is the lowest-risk country and 100 the highest. UCDP runs about a month behind.',
  violence_risk:
    'The probability that at least 25 people die in organised violence in the country this month or the next. It comes from the deaths UCDP has published for the last 3 and 12 months and from the World Bank’s political stability estimate, not from the news, and it changes once a month. Tested on 2024 and 2025: 90% of the countries at 50% or more did have 25 deaths, and 89% of the cases were at 50% or more. It shows where violence is likely to go on. It seldom sees a new conflict coming: it caught 1 of the 44 cases in countries with fewer than 25 deaths over the three months before.',
} as const

export type ScoreKey = keyof typeof SCORE_NOTES
