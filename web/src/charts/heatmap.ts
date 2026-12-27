import { axisX, pointer, raster, rect, ruleY, text, tip } from '@observablehq/plot'
import type { PlotOptions } from '@observablehq/plot'
import type { Mode } from '../theme'
import { NO_DATA, sequentialRamp } from '../theme'
import { baseStyle, tipStyle } from './common'
import { addSteps, countSteps } from './steps'
import type { Step } from './steps'

/** A continent's heading takes the height of two country rows. */
export const HEADER_UNITS = 2

/** One day, or one month, of one country. */
export interface HeatmapCell {
  /** Middle of the day or month (epoch ms): the raster places a sample in the pixel it falls in. */
  t: number
  /** Middle of the country's row, in row units from the top. */
  row: number
  /** Its first day. */
  day: number
  value: number
  iso3: string
  name: string
}

export interface HeatmapRow {
  iso3: string
  name: string
  continent: string
  /** Top of the row, in row units from the top. */
  slot: number
  /** Mean of the score over the days it exists. */
  mean: number
}

export interface HeatmapLayout {
  firstDay: number
  /** The last day, or the first of the last month. */
  lastDay: number
  step: Step
  /** How many days or months. */
  steps: number
  /** Height of the grid in row units: country rows and continent headings. */
  units: number
  rows: HeatmapRow[]
  groups: { continent: string; slot: number }[]
  cells: HeatmapCell[]
}

interface Scored {
  country_iso3: string
  date_day: number
}

/**
 * Countries × days, or × months, each at its first day. Every country with a score on at least one day is a row; the rows are
 * grouped by continent (alphabetical, unknown last) and, within one, sorted by their mean
 * score, highest first. The days run from the first day any country has a score to the
 * last. Null when nothing has a score.
 */
export function heatmapLayout<T extends Scored>(
  index: readonly T[],
  value: (row: T) => number | null,
  countries: ReadonlyMap<string, { name: string; continent: string | null }>,
  step: Step = 'day',
): HeatmapLayout | null {
  const scored = index.flatMap((row) => {
    const v = value(row)
    return v === null ? [] : [{ row, v }]
  })
  if (scored.length === 0) return null

  let firstDay = Infinity
  let lastDay = -Infinity
  const totals = new Map<string, { sum: number; n: number }>()
  for (const { row, v } of scored) {
    firstDay = Math.min(firstDay, row.date_day)
    lastDay = Math.max(lastDay, row.date_day)
    const total = totals.get(row.country_iso3) ?? { sum: 0, n: 0 }
    total.sum += v
    total.n += 1
    totals.set(row.country_iso3, total)
  }

  const OTHER = 'Other'
  const byContinent = new Map<string, Omit<HeatmapRow, 'slot'>[]>()
  for (const [iso3, { sum, n }] of totals) {
    const country = countries.get(iso3)
    const continent = country?.continent ?? OTHER
    const list = byContinent.get(continent) ?? []
    list.push({ iso3, name: country?.name ?? iso3, continent, mean: sum / n })
    byContinent.set(continent, list)
  }
  const continents = [...byContinent.keys()].sort((a, b) =>
    a === OTHER ? 1 : b === OTHER ? -1 : a.localeCompare(b),
  )

  const rows: HeatmapRow[] = []
  const groups: HeatmapLayout['groups'] = []
  let units = 0
  for (const continent of continents) {
    groups.push({ continent, slot: units })
    units += HEADER_UNITS
    const list = (byContinent.get(continent) ?? []).sort(
      (a, b) => b.mean - a.mean || a.name.localeCompare(b.name),
    )
    for (const row of list) {
      rows.push({ ...row, slot: units })
      units += 1
    }
  }

  const slots = new Map(rows.map((r) => [r.iso3, r]))
  const cells = scored.map(({ row, v }): HeatmapCell => {
    const r = slots.get(row.country_iso3)
    return {
      t: (row.date_day + addSteps(row.date_day, 1, step)) / 2,
      row: (r?.slot ?? 0) + 0.5,
      day: row.date_day,
      value: v,
      iso3: row.country_iso3,
      name: r?.name ?? row.country_iso3,
    }
  })

  return {
    firstDay,
    lastDay,
    step,
    steps: countSteps(firstDay, lastDay, step),
    units,
    rows,
    groups,
    cells,
  }
}

/** Calendar months (UTC) of the layout, and the mean score of each row in each month. */
export function monthlyMeans(layout: HeatmapLayout): {
  months: number[]
  means: Map<string, (number | null)[]>
} {
  const months: number[] = []
  const first = new Date(layout.firstDay)
  for (
    let month = Date.UTC(first.getUTCFullYear(), first.getUTCMonth(), 1);
    month <= layout.lastDay;
    month = Date.UTC(new Date(month).getUTCFullYear(), new Date(month).getUTCMonth() + 1, 1)
  ) {
    months.push(month)
  }
  const position = (day: number) => {
    const d = new Date(day)
    const start = new Date(months[0] ?? day)
    return (
      (d.getUTCFullYear() - start.getUTCFullYear()) * 12 + d.getUTCMonth() - start.getUTCMonth()
    )
  }
  const sums = new Map<string, { sum: number; n: number }[]>()
  for (const cell of layout.cells) {
    const list = sums.get(cell.iso3) ?? months.map(() => ({ sum: 0, n: 0 }))
    const bucket = list[position(cell.day)]
    if (bucket) {
      bucket.sum += cell.value
      bucket.n += 1
    }
    sums.set(cell.iso3, list)
  }
  const means = new Map(
    [...sums].map(([iso3, list]) => [iso3, list.map((b) => (b.n === 0 ? null : b.sum / b.n))]),
  )
  return { months, means }
}

const ROW_STEP = 10

/** Within a row's height: over a grey cell, no tip borrows a neighbouring day's score. */
const POINTER_RADIUS = 8
const MARGIN_TOP = 28
const MARGIN_BOTTOM = 28

/**
 * The heatmap: one 8px row per country with a 2px gap, one column per day or month, coloured on the
 * sequential ramp from 0 to 100, no-data grey where the country has no score. The
 * grid is a single raster image (about 45,000 cells would be as many SVG elements); the
 * hovered cell gets an outline and a tip, and the selected country an outline around its
 * row and its name in bold.
 */
export function heatmapPlot(
  layout: HeatmapLayout,
  {
    mode,
    width,
    selected,
    label,
    describe,
  }: {
    mode: Mode
    width: number
    selected: string | null
    label: string
    /** The tip of a cell. */
    describe: (cell: HeatmapCell) => string
  },
): PlotOptions {
  const narrow = width < 640
  const marginLeft = narrow ? 110 : 180
  const height = layout.units * ROW_STEP + MARGIN_TOP + MARGIN_BOTTOM
  const x1 = layout.firstDay
  const x2 = addSteps(layout.lastDay, 1, layout.step)
  const chosen = layout.rows.filter((r) => r.iso3 === selected)
  const others = layout.rows.filter((r) => r.iso3 !== selected)
  const names = {
    x: () => x1,
    y: (r: HeatmapRow) => r.slot + 0.5,
    text: 'name',
    textAnchor: 'end',
    dx: -6,
    fontSize: 10,
    lineWidth: (marginLeft - 10) / 10,
    textOverflow: 'ellipsis',
  } as const
  const rowBox = {
    x1: () => x1,
    x2: () => x2,
    y1: (r: HeatmapRow) => r.slot,
    y2: (r: HeatmapRow) => r.slot + 1,
  }
  return {
    width,
    height,
    marginLeft,
    marginRight: 8,
    marginTop: MARGIN_TOP,
    marginBottom: MARGIN_BOTTOM,
    style: baseStyle(),
    x: { type: 'utc', domain: [x1, x2] },
    // Explicit range: row 0 at the top.
    y: { domain: [0, layout.units], range: [MARGIN_TOP, height - MARGIN_BOTTOM], axis: null },
    color: {
      type: 'linear',
      domain: [0, 100],
      clamp: true,
      range: sequentialRamp(mode),
      legend: true,
      label,
    },
    marks: [
      rect(layout.rows, { ...rowBox, fill: NO_DATA[mode] }),
      raster(layout.cells, {
        x: 't',
        y: 'row',
        fill: 'value',
        x1,
        x2,
        y1: 0,
        y2: layout.units,
        width: layout.steps,
        height: layout.units,
        interpolate: 'none',
        imageRendering: 'pixelated',
      }),
      // The 2px gap between rows, in the page colour.
      ruleY(
        layout.rows.flatMap((r) => [r.slot, r.slot + 1]),
        { x1, x2, stroke: 'var(--page)', strokeWidth: 2 },
      ),
      rect(chosen, { ...rowBox, fill: 'none', stroke: 'var(--text-primary)', strokeWidth: 1.5 }),
      text(others, { ...names, fill: 'var(--text-secondary)' }),
      text(chosen, { ...names, fill: 'var(--text-primary)', fontWeight: 700 }),
      text(layout.groups, {
        x: () => x1,
        y: (g: HeatmapLayout['groups'][number]) => g.slot + HEADER_UNITS / 2,
        text: 'continent',
        textAnchor: 'start',
        dx: -marginLeft,
        fontSize: 12,
        fontWeight: 600,
        fill: 'var(--text-primary)',
      }),
      axisX({ anchor: 'top', label: null, ticks: narrow ? 4 : 8 }),
      axisX({ anchor: 'bottom', label: null, ticks: narrow ? 4 : 8 }),
      rect(
        layout.cells,
        pointer({
          px: 't',
          py: 'row',
          maxRadius: POINTER_RADIUS,
          x1: (c: HeatmapCell) => c.day,
          x2: (c: HeatmapCell) => addSteps(c.day, 1, layout.step),
          y1: (c: HeatmapCell) => c.row - 0.5,
          y2: (c: HeatmapCell) => c.row + 0.5,
          fill: 'none',
          stroke: 'var(--text-primary)',
          strokeWidth: 1.5,
        }),
      ),
      tip(
        layout.cells,
        pointer({
          x: 't',
          y: 'row',
          maxRadius: POINTER_RADIUS,
          ...tipStyle(mode),
          title: describe,
        }),
      ),
    ],
  }
}
