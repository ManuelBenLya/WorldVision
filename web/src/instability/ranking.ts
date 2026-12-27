import type { CountryTopStory, CountryViolenceArticles, Driver } from '../data/types'

/** A country joins "Unusual this week" with this many articles about physical violence… */
export const MIN_VIOLENCE_ARTICLES = 50
/** …or with this violence risk: many countries at war get little English-language news. */
export const MIN_RISK = 0.1
export const TOP = 15

/** What moved a country's escalation the most, before its headline. */
export const DRIVER_LABELS: Record<Driver, string> = {
  conflict: 'Conflict',
  protest: 'Protests',
  sentiment: 'Tone of the news',
}

/**
 * The countries "Unusual this week" can list, in the order given. A few odd stories are
 * enough to raise the escalation of a country with little news: Iceland was second in
 * December 2026 with 25 of its 30 articles about violence on two polar bears shot by the
 * police. Without the articles' table (an older export) every country stays.
 */
export function unusualCountries<T extends { country_iso3: string }>(
  ranked: T[],
  articles: CountryViolenceArticles[],
  risk: ReadonlyMap<string, { violence_risk: number }>,
): T[] {
  if (articles.length === 0) return ranked
  const counts = new Map(articles.map((a) => [a.country_iso3, a.violence_articles_7d]))
  return ranked.filter(
    ({ country_iso3 }) =>
      (counts.get(country_iso3) ?? 0) >= MIN_VIOLENCE_ARTICLES ||
      (risk.get(country_iso3)?.violence_risk ?? 0) >= MIN_RISK,
  )
}

/** Each country's most covered story of the kind that drives its score. */
export function firstStories(stories: CountryTopStory[]): Map<string, CountryTopStory> {
  const first = new Map<string, CountryTopStory>()
  for (const story of stories) {
    const known = first.get(story.country_iso3)
    if (!known || story.story_rank < known.story_rank) first.set(story.country_iso3, story)
  }
  return first
}
