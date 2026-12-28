import { createExpression } from '@maplibre/maplibre-gl-style-spec'
import type { StylePropertySpecification } from '@maplibre/maplibre-gl-style-spec'
import { describe, expect, it } from 'vitest'
import type { MapPoint } from '../data/types'
import {
  countryFill,
  escalationValues,
  layersFromParam,
  layersToParam,
  mapStories,
  markedOpacity,
  partFromParam,
} from './mapLayers'

const HOUR = 3_600_000
const NOW = Date.UTC(2026, 11, 27, 14)

const point = (story_id: string, over: Partial<MapPoint> = {}) =>
  ({
    story_id,
    title: story_id,
    importance: 1,
    news_type: 'conflict',
    map_colour: 'conflict',
    geo_precision: 'city',
    geo_source: 'headline',
    lat: 1,
    lon: 2,
    last_seen: NOW - HOUR,
    ...over,
  }) as MapPoint

describe('news layers', () => {
  it('start on for the news scores and off for the violence risk', () => {
    expect(layersFromParam(null, false)).toEqual(['conflict', 'protest'])
    expect(layersFromParam(null, true)).toEqual([])
  })

  it('keep what the reader chooses, all and none included', () => {
    for (const risk of [true, false]) {
      expect(layersFromParam('protest', risk)).toEqual(['protest'])
      for (const layers of [['conflict', 'protest'], ['conflict'], []] as const) {
        expect(layersFromParam(layersToParam(layers, risk), risk)).toEqual(layers)
      }
    }
  })

  it('draw the confirmed stories of the window that have a point', () => {
    const points = [
      point('small'),
      point('big', { importance: 3 }),
      point('protest', { news_type: 'protest', map_colour: 'protest' }),
      point('unconfirmed', { map_colour: null }),
      point('nowhere', { lat: null, lon: null }),
      point('old', { last_seen: NOW - 30 * HOUR }),
    ]
    const ids = (...args: Parameters<typeof mapStories>) =>
      mapStories(...args).map((p) => p.story_id)
    expect(ids(points, ['conflict'], '24h', NOW)).toEqual(['big', 'small'])
    expect(ids(points, ['conflict', 'protest'], '3d', NOW)).toContain('old')
    expect(ids(points, [], '7d', NOW)).toEqual([])
  })
})

describe('escalation values', () => {
  const finland = {
    country_iso3: 'FIN',
    country_name: 'Finland',
    iso_numeric: '246',
    escalation_score: 70,
    conflict_pillar: 100,
    protest_pillar: null,
    sentiment_pillar: 99.6,
  }

  it('are the whole score until the reader chooses a part', () => {
    expect(partFromParam(null).value).toBe('total')
    expect(partFromParam('nonsense').value).toBe('total')
    const value = (param: string | null) =>
      escalationValues([finland], partFromParam(param)).map((v) => v.value)
    expect(value(null)).toEqual([70])
    expect(value('conflict')).toEqual([100])
    expect(value('protest')).toEqual([0])
  })

  it('name every part, whichever colours the map', () => {
    const lines = ['Escalation: 70', 'Conflict 100 · Protests 0 · Sentiment 100']
    for (const param of [null, 'sentiment']) {
      expect(escalationValues([finland], partFromParam(param))[0]?.lines).toEqual(lines)
    }
  })

  it('leave out the countries without a score', () => {
    const unscored = { ...finland, escalation_score: null }
    expect(escalationValues([unscored], partFromParam('conflict'))).toEqual([])
  })
})

describe('country colours', () => {
  const country = (iso_numeric: string | null, value: number) => ({
    country_iso3: 'X',
    country_name: 'X',
    iso_numeric,
    value,
    lines: [],
  })
  const paint = (expression: unknown, iso: string, type = 'color') => {
    const spec = { type, 'property-type': 'data-driven' } as StylePropertySpecification
    const parsed = createExpression(expression, 'paint', spec)
    if (parsed.result === 'error') throw new Error(parsed.value.map((e) => e.message).join())
    return String(parsed.value.evaluate({ zoom: 1 }, { type: 2, properties: { iso } } as never))
  }

  it('follow the value, with a colour of their own for no data', () => {
    const fill = countryFill([country('804', 100), country('246', 0), country(null, 50)], 'risk')
    const colours = ['804', '246', '999'].map((iso) => paint(fill, iso))
    expect(new Set(colours).size).toBe(3)
    expect(paint(countryFill([], 'risk'), '804')).toBe(colours[2])
  })

  it('outline the countries at 50 or more', () => {
    const outline = markedOpacity([country('804', 50), country('246', 49.9)])
    expect(['804', '246', '999'].map((iso) => paint(outline, iso, 'number'))).toEqual([
      '1',
      '0',
      '0',
    ])
  })
})
