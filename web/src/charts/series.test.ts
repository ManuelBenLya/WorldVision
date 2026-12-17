import { describe, expect, it } from 'vitest'
import { LINE_SLOTS } from '../theme'
import { heatmapLayout } from './heatmap'
import { buildLines, dodge, lineValues, MAX_LINES, rangeDays, scaleTop } from './series'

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
