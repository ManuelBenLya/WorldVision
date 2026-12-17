import type { Country, CountryDayNews } from '../data/types'

export const DAY = 86_400_000

/** A share of a country's stories only for countries with enough of them (otherwise
 *  one story swings it). */
export const MIN_STORIES_FOR_SHARES = 20

export const PERIODS = [1, 7, 30, 90] as const
export type Period = (typeof PERIODS)[number]
export const DEFAULT_PERIOD: Period = 7

/** The continent filter's option for the global stories, which have no country: with it,
 *  ticking every option counts the same as no filter. */
export const GLOBAL = 'Global'

export const MEASURES = {
  stories: 'Stories',
  share: 'Share of the country’s stories',
} as const
export type Measure = keyof typeof MEASURES

/** The days with data: the first, the last complete one and how many there are. */
export interface Span {
  first: number
  end: number
  availableDays: number
}

export interface Window extends Span {
  start: number
  previousStart: number
  previousEnd: number
}

/**
 * The span ends on the last complete day: the latest day only counts once the data
 * reaches its last hour.
 */
export function dataSpan(rows: readonly CountryDayNews[], until: number | null): Span {
  let last = 0
  let first = Infinity
  for (const row of rows) {
    last = Math.max(last, row.news_day)
    first = Math.min(first, row.news_day)
  }
  const end = until !== null && new Date(until).getUTCHours() < 23 ? last - DAY : last
  return { first, end, availableDays: Math.max(0, Math.round((end - first) / DAY) + 1) }
}

/** A period is offered once the history is longer than the next shorter period, so that
 *  each button shows something different; the shortest always is. */
export function periodAvailable(period: Period, availableDays: number): boolean {
  const index = PERIODS.indexOf(period)
  const shorter = PERIODS[index - 1]
  return shorter === undefined || availableDays > shorter
}

/** The chosen period, or the longest one offered below it while the history is short. */
export function effectivePeriod(chosen: Period, availableDays: number): Period {
  for (let i = PERIODS.indexOf(chosen); i > 0; i--) {
    const period = PERIODS[i]
    if (period !== undefined && periodAvailable(period, availableDays)) return period
  }
  return PERIODS[0]
}

export function periodWindow(span: Span, period: Period): Window {
  const start = span.end - (period - 1) * DAY
  return { ...span, start, previousStart: start - period * DAY, previousEnd: start - DAY }
}

export function inRange(day: number, start: number, end: number): boolean {
  return day >= start && day <= end
}

/** Rows in a set of continents, GLOBAL standing for the stories without a country; all
 *  rows when the set is empty. */
export function inContinents(
  rows: readonly CountryDayNews[],
  continents: ReadonlySet<string>,
  countries: ReadonlyMap<string, Country>,
): CountryDayNews[] {
  if (continents.size === 0) return [...rows]
  return rows.filter((r) =>
    r.country_iso3 === null
      ? continents.has(GLOBAL)
      : continents.has(countries.get(r.country_iso3)?.continent_name ?? ''),
  )
}

export function totalStories(rows: readonly CountryDayNews[], type: string | null): number {
  let total = 0
  for (const row of rows) if (type === null || row.news_type === type) total += row.stories
  return total
}

export function totalHeadlines(rows: readonly CountryDayNews[], type: string | null): number {
  let total = 0
  for (const row of rows) if (type === null || row.news_type === type) total += row.headlines
  return total
}

export interface TypeTotal {
  news_type: string
  news_type_name: string
  stories: number
  share: number
}

/** Stories per news type, most first, with each type's share of all stories. */
export function typeTotals(rows: readonly CountryDayNews[]): TypeTotal[] {
  const byType = new Map<string, TypeTotal>()
  let all = 0
  for (const row of rows) {
    const total = byType.get(row.news_type) ?? {
      news_type: row.news_type,
      news_type_name: row.news_type_name,
      stories: 0,
      share: 0,
    }
    total.stories += row.stories
    all += row.stories
    byType.set(row.news_type, total)
  }
  return [...byType.values()]
    .map((t) => ({ ...t, share: all ? t.stories / all : 0 }))
    .sort((a, b) => b.stories - a.stories || a.news_type_name.localeCompare(b.news_type_name))
}

export interface CountryTotals {
  country_iso3: string
  country_name: string
  iso_numeric: string | null
  /** All the country's stories, whatever their type. */
  all_stories: number
  /** Stories of the chosen type (all of them when no type is chosen). */
  stories: number
  headlines: number
  /** stories / all_stories; null below MIN_STORIES_FOR_SHARES. */
  share: number | null
  top_type: string | null
}

/** Totals per country (global stories left out), for the chosen type or all types. */
export function countryTotals(
  rows: readonly CountryDayNews[],
  type: string | null,
  countries: ReadonlyMap<string, Country>,
): CountryTotals[] {
  const byCountry = new Map<
    string,
    Omit<CountryTotals, 'share' | 'top_type'> & { types: Map<string, number> }
  >()
  for (const row of rows) {
    if (row.country_iso3 === null) continue
    let totals = byCountry.get(row.country_iso3)
    if (!totals) {
      const country = countries.get(row.country_iso3)
      totals = {
        country_iso3: row.country_iso3,
        country_name: country?.country_name ?? row.country_iso3,
        iso_numeric: country?.country_iso_numeric ?? null,
        all_stories: 0,
        stories: 0,
        headlines: 0,
        types: new Map(),
      }
      byCountry.set(row.country_iso3, totals)
    }
    totals.all_stories += row.stories
    totals.types.set(row.news_type_name, (totals.types.get(row.news_type_name) ?? 0) + row.stories)
    if (type === null || row.news_type === type) {
      totals.stories += row.stories
      totals.headlines += row.headlines
    }
  }
  return [...byCountry.values()].map(({ types, ...totals }) => {
    let top: string | null = null
    let most = 0
    for (const [name, n] of types) {
      if (n > most || (n === most && top !== null && name < top)) {
        top = name
        most = n
      }
    }
    return {
      ...totals,
      share:
        totals.all_stories >= MIN_STORIES_FOR_SHARES ? totals.stories / totals.all_stories : null,
      top_type: top,
    }
  })
}

export interface TypeTrend {
  news_type: string
  news_type_name: string
  total: number
  points: { day: number; stories: number }[]
}

/** Stories per day of each type over [start, end], zero on days without any; types with
 *  the most stories first. */
export function typeTrends(
  rows: readonly CountryDayNews[],
  start: number,
  end: number,
): TypeTrend[] {
  const days = Math.max(0, Math.round((end - start) / DAY) + 1)
  const byType = new Map<string, TypeTrend>()
  for (const row of rows) {
    if (!inRange(row.news_day, start, end)) continue
    let trend = byType.get(row.news_type)
    if (!trend) {
      trend = {
        news_type: row.news_type,
        news_type_name: row.news_type_name,
        total: 0,
        points: Array.from({ length: days }, (_, i) => ({ day: start + i * DAY, stories: 0 })),
      }
      byType.set(row.news_type, trend)
    }
    const point = trend.points[Math.round((row.news_day - start) / DAY)]
    if (point) point.stories += row.stories
    trend.total += row.stories
  }
  return [...byType.values()].sort(
    (a, b) => b.total - a.total || a.news_type_name.localeCompare(b.news_type_name),
  )
}
