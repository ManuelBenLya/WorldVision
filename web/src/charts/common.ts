import { barX, geo, ruleX, text } from '@observablehq/plot'
import type { Markish, PlotOptions } from '@observablehq/plot'
import { feature } from 'topojson-client'
import type { GeometryCollection, Topology } from 'topojson-specification'
import world from 'world-atlas/countries-110m.json'
import type { Mode } from '../theme'
import { BAR, NO_DATA, SURFACE } from '../theme'

export const FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'

const compactNumber = new Intl.NumberFormat('en-US', { notation: 'compact' })

const fullNumber = new Intl.NumberFormat('en-US')

/**
 * One format for every tick of an axis, chosen by its largest value: in full below
 * 10,000, compact (10K, 2.5M) from there on.
 */
export function tickFormatFor(max: number): (value: number) => string {
  const format = Math.abs(max) < 10_000 ? fullNumber : compactNumber
  return (value) => format.format(value)
}

/** Axis and text colours come from CSS (--text-secondary): Plot draws with currentColor. */
export function baseStyle(): PlotOptions['style'] {
  return {
    background: 'transparent',
    color: 'var(--text-secondary)',
    fontFamily: FONT,
    fontSize: '12px',
  }
}

export function tipStyle(mode: Mode) {
  return { fill: SURFACE[mode], stroke: 'var(--border-strong)', textPadding: 8 }
}

type CountryFeature = GeoJSON.Feature<GeoJSON.MultiPolygon | GeoJSON.Polygon, { name: string }>

const topology = world as unknown as Topology<{ countries: GeometryCollection<{ name: string }> }>

/** Natural Earth 1:110m countries (world-atlas), keyed by ISO 3166 numeric code. */
export const COUNTRY_SHAPES = feature(topology, topology.objects.countries).features.filter(
  (f): f is CountryFeature => f.id !== '010' && f.geometry.type !== 'Point', // not Antarctica
)

export interface ChoroplethDatum {
  shape: CountryFeature
  name: string
  value: number
  label: string
}

/**
 * A world choropleth: countries without a value in the no-data grey, the rest coloured by
 * `color`, separated by surface-coloured borders. Centred on the Atlantic.
 */
export function choropleth(
  data: ChoroplethDatum[],
  { mode, color, height }: { mode: Mode; color: PlotOptions['color']; height: number },
): PlotOptions {
  const marks: Markish[] = [
    geo(COUNTRY_SHAPES, { fill: NO_DATA[mode], stroke: SURFACE[mode], strokeWidth: 0.6 }),
    geo(data, {
      geometry: 'shape',
      fill: 'value',
      stroke: SURFACE[mode],
      strokeWidth: 0.6,
      tip: { ...tipStyle(mode), format: { fill: false } },
      channels: { Country: 'name', Value: 'label' },
    }),
  ]
  return {
    // Fitted to the countries, not the sphere: Antarctica is left out.
    projection: {
      type: 'equal-earth',
      rotate: [0, 0],
      domain: { type: 'FeatureCollection', features: COUNTRY_SHAPES },
    },
    height,
    style: baseStyle(),
    color,
    marks,
  }
}

/**
 * Horizontal bars, one series: 4px rounded data end, square at the baseline, at most
 * 24px thick, the value printed at the tip.
 */
export function horizontalBars<T>(
  rows: T[],
  {
    x,
    y,
    format,
    mode,
    xLabel,
    domain,
    marginLeft = 130,
    axisFormat,
  }: {
    x: (row: T) => number
    y: (row: T) => string
    format: (value: number) => string
    mode: Mode
    xLabel: string
    domain?: [number, number]
    /** Room for the row labels. */
    marginLeft?: number
    /** The x axis's tick labels; by default numbers sized to the largest value. */
    axisFormat?: (value: number) => string
  },
): PlotOptions {
  const step = 30
  return {
    height: rows.length * step + 40,
    marginLeft,
    marginRight: 40,
    style: baseStyle(),
    // The section title names the measure: no axis title to collide with the ticks.
    x: {
      label: null,
      grid: true,
      domain,
      nice: !domain,
      ariaLabel: xLabel,
      tickFormat: axisFormat ?? tickFormatFor(domain?.[1] ?? Math.max(0, ...rows.map(x))),
    },
    y: { label: null, domain: rows.map(y), padding: 0.2, tickSize: 0 },
    marks: [
      barX(rows, {
        x,
        y,
        fill: BAR[mode],
        rx2: 4,
        insetTop: 0,
        // Out of the pointer pool: a pooled tip renders on the next frame, so a click that
        // follows the pointer at once (a tap, a test) would read the previous bar.
        tip: { ...tipStyle(mode), format: { x: (v: number) => format(v), y: true }, pool: false },
      }),
      text(rows, {
        x,
        y,
        text: (row: T) => format(x(row)),
        textAnchor: 'start',
        dx: 6,
        fill: 'var(--text-primary)',
      }),
      ruleX([domain?.[0] ?? 0], { stroke: 'var(--axis)' }),
    ],
  }
}
