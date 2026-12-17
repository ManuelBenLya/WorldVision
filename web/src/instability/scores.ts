/**
 * What each score of the instability index means, shown under the charts that draw it.
 * Keep in step with docs/index-methodology.md.
 */
export const SCORE_NOTES = {
  escalation_score:
    'How unusual the country’s news was over the 7 days, compared with its own previous 12 weeks: the conflict (45%), protest (30%) and sentiment (25%) pillars combined. 0 is a normal week for that country and 100 is far above its normal. Each country is compared with itself, so a quiet country can score high and a country at war can score 0 when this week looks like the previous ones. It does not measure violence.',
  conflict_pillar:
    'How far the share of the country’s news events that are coercion or armed violence (threats, assaults, fighting: CAMEO codes 15–20) rose above its own normal over the 7 days. 0 means at or below normal; 100 means three standard deviations above it or more.',
  protest_pillar:
    'How far the share of the country’s news events that are protests (demonstrations, strikes, blockades, riots: CAMEO code 14) rose above its own normal over the 7 days. 0 means at or below normal; 100 means three standard deviations above it or more.',
  sentiment_pillar:
    'How far the coverage turned more negative than the country’s normal over the 7 days: the tone of the articles and the Goldstein scale, which rates events from hostile (−10) to cooperative (+10). Only a worsening counts: 0 means as usual or better.',
  instability_score:
    'The average of escalation and baseline risk: an unusual week in a country that is already at risk scores highest.',
  baseline_risk:
    'The structural level of risk, not this week’s change: deaths in organised violence per inhabitant over the past 12 months (UCDP, 60%) and the World Bank’s political stability estimate (40%), each ranked against every country. 0 is the lowest-risk country and 100 the highest. UCDP runs about a month behind.',
} as const

export type ScoreKey = keyof typeof SCORE_NOTES
