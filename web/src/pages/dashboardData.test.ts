import { describe, expect, it } from 'vitest'
import type { Country, CountryDayNews } from '../data/types'
import {
  countryTotals,
  dataSpan,
  DAY,
  effectivePeriod,
  GLOBAL,
  inContinents,
  MIN_STORIES_FOR_SHARES,
  periodAvailable,
  periodWindow,
  totalStories,
  typeTotals,
  typeTrends,
} from './dashboardData'

const day0 = Date.UTC(2026, 11, 1)

function row(overrides: Partial<CountryDayNews>): CountryDayNews {
  return {
    news_day: day0,
    country_iso3: 'FRA',
    news_type: 'politics',
    news_type_name: 'Politics',
    stories: 1,
    headlines: 1,
    ...overrides,
  }
}

const countries = new Map<string, Country>([
  [
    'FRA',
    {
      country_iso3: 'FRA',
      country_iso2: 'FR',
      country_iso_numeric: '250',
      country_name: 'France',
      continent_name: 'Europe',
      population: null,
    },
  ],
  [
    'KEN',
    {
      country_iso3: 'KEN',
      country_iso2: 'KE',
      country_iso_numeric: '404',
      country_name: 'Kenya',
      continent_name: 'Africa',
      population: null,
    },
  ],
])

describe('periodWindow', () => {
  const rows = Array.from({ length: 40 }, (_, i) => row({ news_day: day0 + i * DAY }))
  const lastDay = day0 + 39 * DAY

  it('leaves out the latest day until the data reaches its last hour', () => {
    const window = periodWindow(dataSpan(rows, lastDay + 13 * 3_600_000), 7)
    expect(window.end).toBe(lastDay - DAY)
    expect(window.start).toBe(lastDay - 7 * DAY)
    expect(window.previousEnd).toBe(window.start - DAY)
    expect(window.previousStart).toBe(window.start - 7 * DAY)
    expect(window.availableDays).toBe(39)
  })

  it('counts the latest day once it is complete', () => {
    expect(dataSpan(rows, lastDay + 23.5 * 3_600_000).end).toBe(lastDay)
  })
})

describe('periods', () => {
  it('offers a period once the history is longer than the next shorter one', () => {
    expect(periodAvailable(1, 0)).toBe(true)
    expect(periodAvailable(7, 1)).toBe(false)
    expect(periodAvailable(7, 2)).toBe(true)
    expect(periodAvailable(30, 7)).toBe(false)
    expect(periodAvailable(30, 8)).toBe(true)
    expect(periodAvailable(90, 31)).toBe(true)
  })

  it('falls back to the longest period offered below the chosen one', () => {
    expect(effectivePeriod(90, 5)).toBe(7)
    expect(effectivePeriod(30, 0)).toBe(1)
    expect(effectivePeriod(7, 5)).toBe(7)
    expect(effectivePeriod(90, 40)).toBe(90)
  })
})

describe('inContinents', () => {
  const rows = [row({}), row({ country_iso3: 'KEN' }), row({ country_iso3: null })]

  it('keeps every row, global stories included, when no continent is chosen', () => {
    expect(inContinents(rows, new Set(), countries)).toHaveLength(3)
  })

  it('leaves global stories out of a continent', () => {
    expect(inContinents(rows, new Set(['Africa']), countries).map((r) => r.country_iso3)).toEqual([
      'KEN',
    ])
  })

  it('counts the same with every option ticked as with none', () => {
    expect(inContinents(rows, new Set(['Africa', 'Europe', GLOBAL]), countries)).toHaveLength(3)
    expect(inContinents(rows, new Set([GLOBAL]), countries).map((r) => r.country_iso3)).toEqual([
      null,
    ])
  })
})

describe('typeTotals', () => {
  it('sums stories per type, most first, with their share', () => {
    const totals = typeTotals([
      row({ stories: 3 }),
      row({ news_type: 'sport', news_type_name: 'Sport', stories: 1 }),
      row({ country_iso3: 'KEN', stories: 4 }),
    ])
    expect(totals.map((t) => [t.news_type, t.stories, t.share])).toEqual([
      ['politics', 7, 7 / 8],
      ['sport', 1, 1 / 8],
    ])
  })
})

describe('countryTotals', () => {
  const rows = [
    row({ stories: MIN_STORIES_FOR_SHARES, headlines: 30 }),
    row({ news_type: 'sport', news_type_name: 'Sport', stories: 5, headlines: 6 }),
    row({ country_iso3: 'KEN', news_type: 'sport', news_type_name: 'Sport', stories: 2 }),
    row({ country_iso3: null, stories: 9 }),
  ]

  it('counts all types, or the chosen one, and leaves global stories out', () => {
    const all = countryTotals(rows, null, countries)
    expect(all.map((t) => [t.country_iso3, t.stories, t.headlines, t.top_type])).toEqual([
      ['FRA', MIN_STORIES_FOR_SHARES + 5, 36, 'Politics'],
      ['KEN', 2, 1, 'Sport'],
    ])
  })

  it('gives a share only to countries with enough stories', () => {
    const sport = countryTotals(rows, 'sport', countries)
    const france = sport.find((t) => t.country_iso3 === 'FRA')
    expect(france?.stories).toBe(5)
    expect(france?.share).toBeCloseTo(5 / (MIN_STORIES_FOR_SHARES + 5))
    expect(sport.find((t) => t.country_iso3 === 'KEN')?.share).toBeNull()
  })

  it('totals stories for a type', () => {
    expect(totalStories(rows, 'sport')).toBe(7)
    expect(totalStories(rows, null)).toBe(MIN_STORIES_FOR_SHARES + 16)
  })
})

describe('typeTrends', () => {
  it('fills every day of the period, zero when a type has no story', () => {
    const trends = typeTrends(
      [
        row({ stories: 2 }),
        row({ news_day: day0 + 2 * DAY, stories: 3 }),
        row({ news_day: day0 + 9 * DAY, stories: 50 }),
        row({ news_type: 'sport', news_type_name: 'Sport' }),
      ],
      day0,
      day0 + 2 * DAY,
    )
    expect(trends.map((t) => t.news_type)).toEqual(['politics', 'sport'])
    expect(trends[0]?.points.map((p) => p.stories)).toEqual([2, 0, 3])
    expect(trends[0]?.total).toBe(5)
  })
})
