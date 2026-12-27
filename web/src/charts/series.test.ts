import { describe, expect, it } from 'vitest'
import { LINE_SLOTS } from '../theme'
import { heatmapLayout } from './heatmap'
import {
  buildLines,
  dodge,
  lineValues,
  MAX_LINES,
  rangeDays,
  scaleTop,
  topCountries,
} from './series'

const DAY = 86_400_000
const d = (iso: string) => Date.parse(`${iso}T00:00:00Z`)

const countries = new Map([
  ['COL', { name: 'Colombia', continent: 'South America' }],
  ['ECU', { name: 'Ecuador', continent: 'South America' }],
  ['KEN', { name: 'Kenya', continent: 'Africa' }],
])

const rows = [
  { country_iso3: 'COL', date_day: d('2026-03-01'), score: 10 },
  { country_iso3: 'COL', date_day: d('2026-03-03'), score: 30 },
  { country_iso3: 'ECU', date_day: d('2026-03-01'), score: 50 },
  { country_iso3: 'KEN', date_day: d('2026-03-02'), score: 5 },
]

function layoutOf() {
  const layout = heatmapLayout(rows, (r) => r.score, countries)
  if (!layout) throw new Error('no layout')
  return layout
}

describe('lineValues', () => {
  it('averages a continent over its countries with a score that day', () => {
    const values = lineValues(layoutOf())
    expect(values.continents.get('South America')?.get(d('2026-03-01'))).toBe(30)
    expect(values.continents.get('South America')?.get(d('2026-03-03'))).toBe(30)
    expect(values.countries.get('COL')?.get(d('2026-03-03'))).toBe(30)
  })
})

describe('rangeDays', () => {
  it('ends on the last day and never starts before the first', () => {
    const layout = layoutOf()
    expect(rangeDays(layout, 'all')).toEqual([d('2026-03-01'), d('2026-03-03')])
    expect(rangeDays(layout, '1m')).toEqual([d('2026-03-01'), d('2026-03-03')])
  })
})

describe('buildLines', () => {
  const values = lineValues(layoutOf())
  const range: [number, number] = [d('2026-03-01'), d('2026-03-03')]

  it('leaves a gap (NaN) where a line has no score, and keeps its last value', () => {
    const [line] = buildLines(
      [{ key: 'COL', label: 'Colombia', values: values.countries.get('COL') }],
      range,
      'light',
    )
    expect(line?.points.map((p) => p.value)).toEqual([10, NaN, 30])
    expect(line?.last).toEqual({ day: d('2026-03-03'), value: 30 })
  })

  it('takes the palette slots in order, and at most MAX_LINES lines', () => {
    const series = Array.from({ length: MAX_LINES + 2 }, (_, i) => ({
      key: String(i),
      label: String(i),
      values: undefined,
    }))
    const lines = buildLines(series, range, 'dark')
    expect(lines).toHaveLength(MAX_LINES)
    expect(lines.map((l) => l.colour)).toEqual(
      LINE_SLOTS.slice(0, MAX_LINES).map((slot) => slot.dark),
    )
    expect(lines[0]?.last).toBeNull()
    expect(lines[0]?.points).toHaveLength(3)
    expect(lines[0]?.points[1]?.day).toBe(d('2026-03-01') + DAY)
  })
})

describe('dodge', () => {
  it('moves labels apart, keeping their order and the bounds', () => {
    expect(dodge([50, 51, 10], 5, 0, 100)).toEqual([50, 55, 10])
    expect(dodge([99, 98], 5, 0, 100)).toEqual([100, 95])
    expect(dodge([1, 0], 5, 0, 100)).toEqual([5, 0])
  })
})

describe('scaleTop', () => {
  const line = (values: number[]) => ({
    key: 'k',
    label: 'k',
    colour: '#000',
    points: values.map((value, i) => ({ day: i * DAY, value })),
    last: null,
  })

  it('rounds the highest value up to a multiple of 20, between 20 and 100', () => {
    expect(scaleTop([line([3, NaN, 12])])).toBe(20)
    expect(scaleTop([line([21]), line([39.5])])).toBe(40)
    expect(scaleTop([line([100])])).toBe(100)
    expect(scaleTop([line([NaN])])).toBe(20)
  })
})

describe('topCountries', () => {
  // Over 10 days: ARG scored every day (mean 20), BRA every day (mean 30), CHL on 9 of 10
  // (mean 50), PER on 2 (mean 90, left out: too few days with a score).
  const days = Array.from({ length: 10 }, (_, i) => d('2026-03-01') + i * DAY)
  const scores = [
    ...days.map((day) => ({ country_iso3: 'ARG', date_day: day, score: 20 })),
    ...days.map((day) => ({ country_iso3: 'BRA', date_day: day, score: 30 })),
    ...days.slice(1).map((day) => ({ country_iso3: 'CHL', date_day: day, score: 50 })),
    ...days.slice(0, 2).map((day) => ({ country_iso3: 'PER', date_day: day, score: 90 })),
  ]
  const names = new Map(
    ['ARG', 'BRA', 'CHL', 'PER'].map((iso3) => [iso3, { name: iso3, continent: 'South America' }]),
  )
  const layout = heatmapLayout(scores, (r) => r.score, names)
  if (!layout) throw new Error('no layout')
  const values = lineValues(layout)
  const range: [number, number] = [days[0] ?? 0, days[9] ?? 0]

  it('ranks by the mean over the range, among countries scored on 90% of its days', () => {
    expect(topCountries(layout, values, 'South America', range).map((c) => c.iso3)).toEqual([
      'CHL',
      'BRA',
      'ARG',
    ])
    expect(topCountries(layout, values, 'South America', range, 'mean', 2)).toHaveLength(2)
  })

  it('judges the share on the days shown', () => {
    // On the first two days only, PER has a score on both and leads; CHL has one of two.
    const firstTwo: [number, number] = [days[0] ?? 0, days[1] ?? 0]
    expect(topCountries(layout, values, 'South America', firstTwo).map((c) => c.iso3)).toEqual([
      'PER',
      'BRA',
      'ARG',
    ])
  })
})

describe('a history by month', () => {
  const month = (iso3: string, start: string, value: number) => ({
    country_iso3: iso3,
    date_day: d(start),
    value,
  })
  const countries = new Map(
    ['NGA', 'ZAF', 'GHA'].map((iso3) => [iso3, { name: iso3, continent: 'Africa' }]),
  )
  const layout = heatmapLayout(
    ['2025-12-01', '2026-01-01', '2026-02-01'].flatMap((start, i) => [
      month('NGA', start, 99),
      month('ZAF', start, 1 + 30 * i),
      month('GHA', start, 0.2 * i),
    ]),
    (r) => r.value,
    countries,
    'month',
  )
  if (!layout) throw new Error('no layout')

  it('has a step a month, whatever its length', () => {
    expect(layout.steps).toBe(3)
    expect(layout.cells.at(-1)?.t).toBe(d('2026-02-15'))
    const [line] = buildLines(
      [{ key: 'ZAF', label: 'ZAF', values: lineValues(layout).countries.get('ZAF') }],
      rangeDays(layout, 'all'),
      'light',
      'month',
    )
    expect(line?.points.map((p) => p.value)).toEqual([1, 31, 61])
    expect(rangeDays(layout, '6m')).toEqual([d('2025-12-01'), d('2026-02-01')])
  })

  it('ranks by change, without the flat lines', () => {
    const top = topCountries(
      layout,
      lineValues(layout),
      'Africa',
      rangeDays(layout, 'all'),
      'change',
    )
    expect(top.map((c) => c.iso3)).toEqual(['ZAF'])
  })

  it('ranks the whole world without a continent', () => {
    const world = topCountries(layout, lineValues(layout), null, rangeDays(layout, 'all'))
    expect(world.map((c) => c.iso3)).toEqual(['NGA', 'ZAF', 'GHA'])
  })
})
