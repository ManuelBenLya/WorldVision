import { describe, expect, it } from 'vitest'
import type { MapPoint } from '../data/types'
import {
  daysInWindow,
  DEFAULT_FILTERS,
  effectiveCategories,
  filterStories,
  filtersFromParams,
  filtersToParams,
  radiusScale,
  spiralPositions,
  topStories,
} from './filters'

const HOUR = 3_600_000
const anchor = Date.UTC(2026, 11, 4, 13, 15)

function point(overrides: Partial<MapPoint>): MapPoint {
  return {
    story_id: '0000000000000000',
    title: 'A headline',
    source_name: 'example.com',
    n_outlets: 1,
    importance: 1,
    category_key: 'protest',
    category_name: 'Protest',
    topic_name: 'Protests and rallies',
    location_name: 'Paris, France',
    country_iso3: 'FRA',
    geo_precision: 'city',
    lat: 48.85,
    lon: 2.35,
    last_seen: anchor,
    ...overrides,
  }
}

describe('URL filters', () => {
  it('round-trip without writing the defaults', () => {
    expect(filtersToParams(DEFAULT_FILTERS, new URLSearchParams()).toString()).toBe('')
    const filters = {
      ...DEFAULT_FILTERS,
      window: '7d' as const,
      categories: ['protest', 'armed_violence'],
      countries: ['FRA', 'ESP'],
      query: 'strike',
      topN: 1500,
      includeCountryLevel: true,
      view: 'density' as const,
      blurImages: true,
    }
    const params = filtersToParams(filters, new URLSearchParams('story=00006b6330883548'))
    expect(params.get('story')).toBe('00006b6330883548')
    expect(filtersFromParams(params)).toEqual(filters)
  })

  it('fall back to the defaults on values a reader typed by hand', () => {
    const filters = filtersFromParams(new URLSearchParams('window=2y&top=999999&view=3d'))
    expect(filters.window).toBe('24h')
    expect(filters.topN).toBe(DEFAULT_FILTERS.topN)
    expect(filters.view).toBe('stories')
  })

  it('tell "no category selected" apart from the default', () => {
    expect(filtersFromParams(new URLSearchParams('cat=')).categories).toEqual([])
    expect(filtersFromParams(new URLSearchParams()).categories).toBeNull()
  })
})

describe('effectiveCategories', () => {
  it('hides other news by default only', () => {
    const available = ['protest', 'other_news', 'armed_violence']
    expect([...effectiveCategories(DEFAULT_FILTERS, available)]).toEqual([
      'protest',
      'armed_violence',
    ])
    const chosen = { ...DEFAULT_FILTERS, categories: ['other_news'] }
    expect([...effectiveCategories(chosen, available)]).toEqual(['other_news'])
  })
})

describe('daysInWindow', () => {
  it('names every UTC day the window touches', () => {
    expect([...daysInWindow(anchor, HOUR)]).toEqual(['2026-12-04'])
    expect([...daysInWindow(anchor, 24 * HOUR)]).toEqual(['2026-12-03', '2026-12-04'])
    expect(daysInWindow(anchor, 7 * 24 * HOUR).size).toBe(8)
  })
})

describe('filterStories', () => {
  const points = [
    point({ story_id: 'b', importance: 5 }),
    point({ story_id: 'a', importance: 5 }),
    point({ story_id: 'old', importance: 9, last_seen: anchor - 2 * 24 * HOUR }),
    point({ story_id: 'country', importance: 8, geo_precision: 'country' }),
    point({ story_id: 'spain', importance: 7, country_iso3: 'ESP', title: 'Strike in Madrid' }),
    point({ story_id: 'other', importance: 6, category_key: 'statements' }),
  ]
  const categories = new Set(['protest'])

  const ids = (stories: MapPoint[]) => stories.map((p) => p.story_id)

  it('keeps the window, drops country-level stories and sorts by importance', () => {
    const { matching, shown } = filterStories(points, DEFAULT_FILTERS, categories, anchor)
    expect(ids(matching).sort()).toEqual(['a', 'b', 'spain'])
    expect(ids(shown)).toEqual(['spain', 'a', 'b'])
  })

  it('filters by country and headline, and caps what the map shows', () => {
    const byCountry = { ...DEFAULT_FILTERS, countries: ['FRA'], includeCountryLevel: true }
    expect(ids(filterStories(points, byCountry, categories, anchor).shown)).toEqual([
      'country',
      'a',
      'b',
    ])
    const byQuery = { ...DEFAULT_FILTERS, query: '  STRIKE ' }
    expect(ids(filterStories(points, byQuery, categories, anchor).matching)).toEqual(['spain'])
    // The cut falls inside a tie (a and b): the id decides, as a full sort would.
    const top = { ...DEFAULT_FILTERS, topN: 2 }
    expect(ids(filterStories(points, top, categories, anchor).shown)).toEqual(['spain', 'a'])
  })
})

describe('topStories', () => {
  it('matches a full sort, ties included', () => {
    const stories = Array.from({ length: 500 }, (_, i) =>
      point({ story_id: (i * 7919).toString(16).padStart(8, '0'), importance: i % 13 }),
    )
    const full = stories.toSorted(
      (a, b) => b.importance - a.importance || a.story_id.localeCompare(b.story_id),
    )
    for (const n of [1, 37, 250, 499, 500, 600]) {
      expect(topStories(stories, n)).toEqual(full.slice(0, n))
    }
  })
})

describe('spiralPositions', () => {
  it('leaves the first story of a place on it and spreads the rest apart', () => {
    const shared = [point({}), point({}), point({}), point({ lat: 10, lon: 10 })]
    const positions = spiralPositions(shared)
    expect(positions[0]).toEqual([2.35, 48.85])
    expect(positions[3]).toEqual([10, 10])
    const unique = new Set(positions.map(([lon, lat]) => `${lon.toFixed(6)},${lat.toFixed(6)}`))
    expect(unique.size).toBe(4)
    // Deterministic: the same input gives the same layout.
    expect(spiralPositions(shared)).toEqual(positions)
  })

  it('never pushes a story past the poles the map can draw', () => {
    const polar = Array.from({ length: 30 }, () => point({ lat: 84.99, geo_precision: 'country' }))
    for (const [, lat] of spiralPositions(polar)) expect(Math.abs(lat)).toBeLessThanOrEqual(85)
  })
})

describe('radiusScale', () => {
  it('maps importance onto 3 to 11 pixels, and a single value onto 3', () => {
    const scale = radiusScale([point({ importance: 2 }), point({ importance: 10 })])
    expect(scale(2)).toBe(3)
    expect(scale(10)).toBe(11)
    expect(scale(6)).toBe(7)
    expect(radiusScale([point({ importance: 4 })])(4)).toBe(3)
  })
})
