import { describe, expect, it } from 'vitest'
import type { Country, CountryDay } from '../data/types'
import { absQuantile, countryTotals, dailyTrend, DAY, periodWindow } from './dashboardData'

const day0 = Date.UTC(2026, 10, 1)

function row(overrides: Partial<CountryDay>): CountryDay {
  return {
    country_iso3: 'FRA',
    event_day: day0,
    total_events: 0,
    total_articles: 0,
    protest_events: 0,
    armed_violence_events: 0,
    coercion_events: 0,
    threat_events: 0,
    diplomacy_events: 0,
    cooperation_events: 0,
    conflict_events: 0,
    weighted_avg_tone: null,
    ...overrides,
  } as CountryDay
}

describe('periodWindow', () => {
  const rows = Array.from({ length: 40 }, (_, i) => row({ event_day: day0 + i * DAY }))
  const lastDay = day0 + 39 * DAY

  it('leaves out the latest day until the data reaches its last hour', () => {
    const window = periodWindow(rows, lastDay + 13 * 3_600_000, 7)
    expect(window.end).toBe(lastDay - DAY)
    expect(window.start).toBe(lastDay - 7 * DAY)
    expect(window.previousEnd).toBe(window.start - DAY)
    expect(window.previousStart).toBe(window.start - 7 * DAY)
  })

  it('counts the latest day once it is complete', () => {
    expect(periodWindow(rows, lastDay + 23.5 * 3_600_000, 7).end).toBe(lastDay)
  })

  it('reports how many days there are when fewer than the period', () => {
    expect(periodWindow(rows, lastDay + 23.5 * 3_600_000, 90).availableDays).toBe(40)
  })
})

describe('countryTotals', () => {
  const countries = new Map<string, Country>([
    ['FRA', { country_iso3: 'FRA', country_name: 'France', country_iso_numeric: '250' } as Country],
  ])

  it('re-weights the daily tone by articles instead of averaging the days', () => {
    const [france] = countryTotals(
      [
        row({ total_events: 100, total_articles: 900, weighted_avg_tone: -4 }),
        row({ total_events: 100, total_articles: 100, weighted_avg_tone: 6 }),
      ],
      countries,
    )
    expect(france?.weighted_avg_tone).toBeCloseTo(-3)
    expect(france?.country_name).toBe('France')
    expect(france?.iso_numeric).toBe('250')
  })

  it('derives the ratios from the summed counts', () => {
    const [france] = countryTotals(
      [
        row({ total_events: 1500, protest_events: 30, conflict_events: 300 }),
        row({ total_events: 500, protest_events: 10, conflict_events: 100 }),
      ],
      countries,
    )
    expect(france?.protests_per_1000).toBe(20)
    expect(france?.conflict_share_pct).toBe(20)
  })

  it('has no tone without articles and falls back to the code for an unknown country', () => {
    const [unknown] = countryTotals([row({ country_iso3: 'XKX' })], countries)
    expect(unknown?.weighted_avg_tone).toBeNull()
    expect(unknown?.country_name).toBe('XKX')
    expect(unknown?.protests_per_1000).toBe(0)
  })
})

describe('dailyTrend', () => {
  it('sums the map groups per day across countries, in day order', () => {
    const trend = dailyTrend([
      row({ event_day: day0 + DAY, protest_events: 1 }),
      row({ armed_violence_events: 1, coercion_events: 2, threat_events: 3, diplomacy_events: 4 }),
      row({ country_iso3: 'ESP', cooperation_events: 5, protest_events: 2 }),
    ])
    expect(trend).toEqual([
      { day: day0, conflict: 6, protest: 2, cooperation: 9 },
      { day: day0 + DAY, conflict: 0, protest: 1, cooperation: 0 },
    ])
  })
})

describe('absQuantile', () => {
  it('interpolates the quantile of absolute values', () => {
    expect(absQuantile([-10, 0, 5], 0.5)).toBe(5)
    expect(absQuantile([1, 2, 3, 4, 5], 0.95)).toBeCloseTo(4.8)
  })

  it('never returns a zero-width scale', () => {
    expect(absQuantile([])).toBe(1)
    expect(absQuantile([0, 0])).toBe(1)
  })
})
