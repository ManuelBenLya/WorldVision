import type { Country, CountryDay } from '../data/types'

export const DAY = 86_400_000

/** Ratio metrics only for countries with enough volume (otherwise they are noise). */
export const MIN_EVENTS_FOR_SHARES = 200

export const METRICS = {
  protest_events: { label: 'Protest events', kind: 'sequential', share: false },
  armed_violence_events: { label: 'Armed violence events', kind: 'sequential', share: false },
  protests_per_1000: { label: 'Protests per 1,000 events', kind: 'sequential', share: true },
  conflict_share_pct: { label: 'Conflict share (%)', kind: 'sequential', share: true },
  weighted_avg_tone: { label: 'Average coverage tone', kind: 'diverging', share: true },
} as const

export type Metric = keyof typeof METRICS
export const PERIODS = [7, 30, 90] as const
export type Period = (typeof PERIODS)[number]

export interface CountryTotals {
  country_iso3: string
  country_name: string
  iso_numeric: string | null
  total_events: number
  total_articles: number
  protest_events: number
  armed_violence_events: number
  conflict_events: number
  weighted_avg_tone: number | null
  protests_per_1000: number
  conflict_share_pct: number
}

export interface Window {
  start: number
  end: number
  previousStart: number
  previousEnd: number
  /** Complete days of data before `end`, when fewer than the period. */
  availableDays: number
}

/**
 * The period ends on the last complete day: the latest day only counts once the data
 * reaches its last hour.
 */
export function periodWindow(rows: CountryDay[], until: number | null, period: Period): Window {
  let last = 0
  let first = Infinity
  for (const row of rows) {
    last = Math.max(last, row.event_day)
    first = Math.min(first, row.event_day)
  }
  const end = until !== null && new Date(until).getUTCHours() < 23 ? last - DAY : last
  const start = end - (period - 1) * DAY
  return {
    start,
    end,
    previousStart: start - period * DAY,
    previousEnd: start - DAY,
    availableDays: Math.round((end - first) / DAY) + 1,
  }
}

export function inRange(day: number, start: number, end: number): boolean {
  return day >= start && day <= end
}

export function sum(rows: CountryDay[], field: keyof CountryDay): number {
  let total = 0
  for (const row of rows) total += Number(row[field] ?? 0)
  return total
}

/** Totals per country over a set of days; the daily tone is re-weighted by articles. */
export function countryTotals(
  rows: CountryDay[],
  countries: Map<string, Country>,
): CountryTotals[] {
  const byCountry = new Map<string, CountryTotals & { toneWeight: number; toneArticles: number }>()
  for (const row of rows) {
    let totals = byCountry.get(row.country_iso3)
    if (!totals) {
      const country = countries.get(row.country_iso3)
      totals = {
        country_iso3: row.country_iso3,
        country_name: country?.country_name ?? row.country_iso3,
        iso_numeric: country?.country_iso_numeric ?? null,
        total_events: 0,
        total_articles: 0,
        protest_events: 0,
        armed_violence_events: 0,
        conflict_events: 0,
        weighted_avg_tone: null,
        protests_per_1000: 0,
        conflict_share_pct: 0,
        toneWeight: 0,
        toneArticles: 0,
      }
      byCountry.set(row.country_iso3, totals)
    }
    totals.total_events += row.total_events
    totals.total_articles += row.total_articles
    totals.protest_events += row.protest_events
    totals.armed_violence_events += row.armed_violence_events
    totals.conflict_events += row.conflict_events
    if (row.weighted_avg_tone !== null) {
      totals.toneWeight += row.weighted_avg_tone * row.total_articles
      totals.toneArticles += row.total_articles
    }
  }
  return [...byCountry.values()].map(({ toneWeight, toneArticles, ...totals }) => ({
    ...totals,
    weighted_avg_tone: toneArticles > 0 ? toneWeight / toneArticles : null,
    protests_per_1000: totals.total_events
      ? (1000 * totals.protest_events) / totals.total_events
      : 0,
    conflict_share_pct: totals.total_events
      ? (100 * totals.conflict_events) / totals.total_events
      : 0,
  }))
}

export interface TrendPoint {
  day: number
  conflict: number
  protest: number
  cooperation: number
}

/** Events per day in the three map groups (conflict, protests, cooperation). */
export function dailyTrend(rows: CountryDay[]): TrendPoint[] {
  const byDay = new Map<number, TrendPoint>()
  for (const row of rows) {
    const point = byDay.get(row.event_day) ?? {
      day: row.event_day,
      conflict: 0,
      protest: 0,
      cooperation: 0,
    }
    point.conflict += row.armed_violence_events + row.coercion_events + row.threat_events
    point.protest += row.protest_events
    point.cooperation += row.diplomacy_events + row.cooperation_events
    byDay.set(row.event_day, point)
  }
  return [...byDay.values()].sort((a, b) => a.day - b.day)
}

/** The 95th percentile of absolute values: the diverging scale's limit. */
export function absQuantile(values: number[], q = 0.95): number {
  const sorted = values.map(Math.abs).sort((a, b) => a - b)
  if (!sorted.length) return 1
  const position = (sorted.length - 1) * q
  const low = Math.floor(position)
  const high = Math.ceil(position)
  const value = (sorted[low] ?? 0) + ((sorted[high] ?? 0) - (sorted[low] ?? 0)) * (position - low)
  return value || 1
}
