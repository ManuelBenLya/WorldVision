import { dot, lineY, pointerX, ruleX, ruleY, text, tip } from '@observablehq/plot'
import type { Markish, PlotOptions } from '@observablehq/plot'
import type { Mode } from '../theme'
import { LINE_SLOTS, SURFACE } from '../theme'
import { baseStyle, tipStyle } from './common'
import type { HeatmapLayout } from './heatmap'
import { addSteps, countSteps } from './steps'
import type { Step } from './steps'

/** At most this many lines at once: the palette's first six slots. */
export const MAX_LINES = 6

/** Countries drawn for a continent. */
export const TOP_LINES = 5

/** A continent's top countries need a score on this share of the days shown: countries
 *  that cross the news threshold only when something happens have high averages over
 *  the few days they are scored, and broken lines. */
export const MIN_SCORED_SHARE = 0.9

/** Days, or months, shown by each range button; null is the whole history. */
export const RANGES = {
  day: { '1m': 30, '3m': 91, '6m': 182, all: null },
  month: { '6m': 6, '1y': 12, all: null },
} as const satisfies Record<Step, Partial<Record<string, number | null>>>
export type Range = '1m' | '3m' | '6m' | '1y' | 'all'

/** How a continent's top countries are chosen: the highest averages, or the values that
 *  moved the most, where the highest stay close to the top of the scale. */
export type Rank = 'mean' | 'change'
/** A smaller change over the range, in points, is not worth a line. */
const MIN_CHANGE = 1

/** A day's value is NaN where the line has no score: Plot breaks the line there. */
export interface Line {
  key: string
  label: string
  colour: string
  points: { day: number; value: number }[]
  /** The line's last scored day in the range. */
  last: { day: number; value: number } | null
}

/** Each country's and each continent's score by day. A continent's is the mean of its
 *  countries with a score that day. */
export interface LineValues {
  countries: Map<string, Map<number, number>>
  continents: Map<string, Map<number, number>>
}

export function lineValues(layout: HeatmapLayout): LineValues {
  const continentOf = new Map(layout.rows.map((r) => [r.iso3, r.continent]))
  const countries = new Map<string, Map<number, number>>()
  const sums = new Map<string, Map<number, { sum: number; n: number }>>()
  for (const cell of layout.cells) {
    const days = countries.get(cell.iso3) ?? new Map<number, number>()
    days.set(cell.day, cell.value)
    countries.set(cell.iso3, days)
    const continent = continentOf.get(cell.iso3)
    if (!continent) continue
    const byDay = sums.get(continent) ?? new Map<number, { sum: number; n: number }>()
    const total = byDay.get(cell.day) ?? { sum: 0, n: 0 }
    total.sum += cell.value
    total.n += 1
    byDay.set(cell.day, total)
    sums.set(continent, byDay)
  }
  const continents = new Map(
    [...sums].map(([continent, byDay]) => [
      continent,
      new Map([...byDay].map(([day, { sum, n }]) => [day, sum / n])),
    ]),
  )
  return { countries, continents }
}

/**
 * The `n` countries of a continent, or of the world, that rank highest over [start, end], among those with a
 * score on at least `MIN_SCORED_SHARE` of those days.
 */
export function topCountries(
  layout: HeatmapLayout,
  values: LineValues,
  /** Null for the whole world. */
  continent: string | null,
  [start, end]: [number, number],
  by: Rank = 'mean',
  n: number = TOP_LINES,
): { iso3: string; name: string; rank: number }[] {
  const days = countSteps(start, end, layout.step)
  const ranked: { iso3: string; name: string; rank: number }[] = []
  for (const row of layout.rows) {
    if (continent !== null && row.continent !== continent) continue
    let sum = 0
    let scored = 0
    let min = Infinity
    let max = -Infinity
    for (const [day, value] of values.countries.get(row.iso3) ?? []) {
      if (day < start || day > end) continue
      sum += value
      scored += 1
      min = Math.min(min, value)
      max = Math.max(max, value)
    }
    if (scored === 0 || scored < MIN_SCORED_SHARE * days) continue
    if (by === 'change' && max - min < MIN_CHANGE) continue
    ranked.push({
      iso3: row.iso3,
      name: row.name,
      rank: by === 'change' ? max - min : sum / scored,
    })
  }
  return ranked.sort((a, b) => b.rank - a.rank || a.name.localeCompare(b.name)).slice(0, n)
}

/** The first and last day a range shows, ending on the layout's last day. */
export function rangeDays(layout: HeatmapLayout, range: Range): [number, number] {
  const steps = (RANGES[layout.step] as Partial<Record<Range, number | null>>)[range] ?? null
  const start = steps === null ? layout.firstDay : addSteps(layout.lastDay, 1 - steps, layout.step)
  return [Math.max(start, layout.firstDay), layout.lastDay]
}

/**
 * One line per series, coloured by its position: the palette's slots in order, never
 * skipping one (see LINE_SLOTS).
 */
export function buildLines(
  series: { key: string; label: string; values: Map<number, number> | undefined }[],
  [start, end]: [number, number],
  mode: Mode,
  step: Step = 'day',
): Line[] {
  return series.slice(0, MAX_LINES).map(({ key, label, values }, i) => {
    const points: Line['points'] = []
    let last: Line['last'] = null
    for (let day = start; day <= end; day = addSteps(day, 1, step)) {
      const value = values?.get(day)
      points.push({ day, value: value ?? NaN })
      if (value !== undefined) last = { day, value }
    }
    const slot = LINE_SLOTS[i] ?? LINE_SLOTS[0]
    return { key, label, colour: slot ? slot[mode] : 'currentColor', points, last }
  })
}

const MARGIN_TOP = 16
const MARGIN_BOTTOM = 30
const HEIGHT = 340
const LABEL_GAP = 14

/**
 * Moves end labels apart so none is closer than `gap` to the next, keeping their order
 * and staying within [min, max]. Positions are in the same units as `gap`.
 */
export function dodge(positions: number[], gap: number, min: number, max: number): number[] {
  const order = positions.map((p, i) => ({ p, i })).sort((a, b) => a.p - b.p)
  const placed = order.map(({ p }) => p)
  for (let k = 0; k < placed.length; k++) {
    const previous = placed[k - 1]
    const current = placed[k] ?? 0
    placed[k] = Math.max(min, previous === undefined ? current : Math.max(current, previous + gap))
  }
  for (let k = placed.length - 1; k >= 0; k--) {
    const next = placed[k + 1]
    const current = placed[k] ?? 0
    placed[k] = Math.min(next === undefined ? max : next - gap, current)
  }
  const result = new Array<number>(positions.length)
  order.forEach(({ i }, k) => (result[i] = placed[k] ?? 0))
  return result
}

/** The top of the y scale: the highest value rounded up to a multiple of 20, from 20 to
 *  100. Averages of a continent stay low, and a fixed 0–100 would flatten them. */
export function scaleTop(lines: Line[]): number {
  let max = 0
  for (const line of lines) {
    for (const p of line.points) if (p.value > max) max = p.value
  }
  return Math.min(100, Math.max(20, Math.ceil(max / 20) * 20))
}

/**
 * The lines on a scale from 0, 2px wide. Hovering shows a crosshair, a dot on each line and
 * one tip with every line's value that day, highest first. Up to four lines are also
 * named at their ends (moved apart so they do not collide) when the chart is wide enough.
 */
export function linesPlot(
  lines: Line[],
  {
    mode,
    width,
    range,
    format,
  }: {
    mode: Mode
    width: number
    range: [number, number]
    /** How the tip writes a day or month, and a value. */
    format: { date: (day: number) => string; value: (value: number) => string }
  },
): PlotOptions {
  const labelled = lines.length <= 4 && width >= 640
  const marginRight = labelled ? 180 : 12
  const [start, end] = range
  const days = lines[0]?.points.map((p) => p.day) ?? []
  const byDay = days.map((day, i) => {
    const values = lines
      .map((line) => ({ label: line.label, value: line.points[i]?.value ?? NaN }))
      .filter((v) => !Number.isNaN(v.value))
      .sort((a, b) => b.value - a.value)
    return { day, values, top: values[0]?.value ?? 0 }
  })

  const top = scaleTop(lines)
  const marks: Markish[] = [ruleY([0], { stroke: 'var(--axis)' })]
  // Days without a score are bridged by a thin dashed line under the solid one, so a line
  // reads as one without pretending those days had a value.
  for (const line of lines) {
    marks.push(
      lineY(
        line.points.filter((p) => !Number.isNaN(p.value)),
        {
          x: 'day',
          y: 'value',
          stroke: line.colour,
          strokeWidth: 1.5,
          strokeDasharray: '3,3',
          strokeOpacity: 0.7,
        },
      ),
    )
  }
  for (const line of lines) {
    marks.push(
      lineY(line.points, {
        x: 'day',
        y: 'value',
        stroke: line.colour,
        strokeWidth: 2,
        strokeLinejoin: 'round',
        strokeLinecap: 'round',
      }),
    )
  }
  if (labelled) {
    const ends = lines.filter((l) => l.last !== null)
    const plotHeight = HEIGHT - MARGIN_TOP - MARGIN_BOTTOM
    const gap = (LABEL_GAP / plotHeight) * top
    const ys = dodge(
      ends.map((l) => l.last?.value ?? 0),
      gap,
      0,
      top,
    )
    marks.push(
      text(ends, {
        x: () => end,
        y: (_: Line, i: number) => ys[i],
        text: 'label',
        textAnchor: 'start',
        dx: 8,
        fill: 'var(--text-primary)',
        lineWidth: (marginRight - 12) / 12,
        textOverflow: 'ellipsis',
      }),
    )
  }
  marks.push(ruleX(byDay, pointerX({ x: 'day', stroke: 'var(--text-secondary)', strokeWidth: 1 })))
  for (const line of lines) {
    marks.push(
      dot(
        line.points.filter((p) => !Number.isNaN(p.value)),
        pointerX({
          x: 'day',
          y: 'value',
          r: 4,
          fill: line.colour,
          stroke: SURFACE[mode],
          strokeWidth: 2,
        }),
      ),
    )
  }
  marks.push(
    tip(
      byDay,
      pointerX({
        x: 'day',
        y: 'top',
        ...tipStyle(mode),
        title: (d: (typeof byDay)[number]) =>
          [
            format.date(d.day),
            ...(d.values.length === 0
              ? ['No score']
              : d.values.map((v) => `${format.value(v.value)}  ${v.label}`)),
          ].join('\n'),
      }),
    ),
  )
  return {
    width,
    height: HEIGHT,
    marginTop: MARGIN_TOP,
    marginBottom: MARGIN_BOTTOM,
    marginLeft: 36,
    marginRight,
    style: baseStyle(),
    x: { type: 'utc', domain: [start, end], label: null, ticks: width < 640 ? 4 : 8 },
    y: { domain: [0, top], label: null, grid: true, ticks: 5 },
    marks,
  }
}
