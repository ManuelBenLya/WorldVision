import { describe, expect, it } from 'vitest'
import { HEADER_UNITS, heatmapLayout, heatmapPlot, monthlyMeans } from './heatmap'

const DAY = 86_400_000
const d = (iso: string) => Date.parse(`${iso}T00:00:00Z`)

const countries = new Map([
  ['COL', { name: 'Colombia', continent: 'South America' }],
  ['ECU', { name: 'Ecuador', continent: 'South America' }],
  ['KEN', { name: 'Kenya', continent: 'Africa' }],
  ['XKX', { name: 'Kosovo', continent: null }],
])

const rows = [
  { country_iso3: 'COL', date_day: d('2026-02-27'), score: 10 },
  { country_iso3: 'COL', date_day: d('2026-03-02'), score: 30 },
  { country_iso3: 'ECU', date_day: d('2026-03-01'), score: 50 },
  { country_iso3: 'KEN', date_day: d('2026-03-01'), score: 5 },
  { country_iso3: 'XKX', date_day: d('2026-03-02'), score: 0 },
  // No score: no cell, and no row for a country without any.
  { country_iso3: 'KEN', date_day: d('2026-03-02'), score: null },
  { country_iso3: 'FJI', date_day: d('2026-03-02'), score: null },
]

describe('heatmapLayout', () => {
  const layout = heatmapLayout(rows, (r) => r.score, countries)

  it('spans the days with a score', () => {
    expect(layout?.firstDay).toBe(d('2026-02-27'))
    expect(layout?.lastDay).toBe(d('2026-03-02'))
    expect(layout?.steps).toBe(4)
  })

  it('groups continents alphabetically, unknown last, highest mean first', () => {
    expect(layout?.groups.map((g) => g.continent)).toEqual(['Africa', 'South America', 'Other'])
    expect(layout?.rows.map((r) => r.iso3)).toEqual(['KEN', 'ECU', 'COL', 'XKX'])
    // Each continent heading takes HEADER_UNITS, each country one unit.
    expect(layout?.rows.map((r) => r.slot)).toEqual([
      HEADER_UNITS,
      2 * HEADER_UNITS + 1,
      2 * HEADER_UNITS + 2,
      3 * HEADER_UNITS + 3,
    ])
    expect(layout?.units).toBe(3 * HEADER_UNITS + 4)
  })

  it('places each scored day in the middle of its cell', () => {
    expect(layout?.cells).toHaveLength(5)
    const cell = layout?.cells.find((c) => c.iso3 === 'ECU')
    expect(cell).toMatchObject({
      t: d('2026-03-01') + DAY / 2,
      row: 2 * HEADER_UNITS + 1.5,
      value: 50,
      name: 'Ecuador',
    })
  })

  it('is null when nothing has a score', () => {
    expect(heatmapLayout(rows, () => null, countries)).toBeNull()
  })
})

describe('monthlyMeans', () => {
  it('averages each country over the days of each calendar month', () => {
    const layout = heatmapLayout(rows, (r) => r.score, countries)
    if (!layout) throw new Error('no layout')
    const { months, means } = monthlyMeans(layout)
    expect(months).toEqual([d('2026-02-01'), d('2026-03-01')])
    expect(means.get('COL')).toEqual([10, 30])
    expect(means.get('ECU')).toEqual([null, 50])
  })
})

describe('heatmapPlot', () => {
  it('gives every row unit 10px between the two axes', () => {
    const layout = heatmapLayout(rows, (r) => r.score, countries)
    if (!layout) throw new Error('no layout')
    const options = heatmapPlot(layout, {
      mode: 'light',
      width: 800,
      selected: 'COL',
      label: 'X',
      describe: (c) => c.name,
    })
    expect(options.height).toBe(layout.units * 10 + 56)
    expect(options.y?.domain).toEqual([0, layout.units])
    expect(options.y?.range).toEqual([28, layout.units * 10 + 28])
  })
})
