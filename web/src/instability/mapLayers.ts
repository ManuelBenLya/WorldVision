import type { ExpressionSpecification } from 'maplibre-gl'
import type { MapPoint, PlacedPoint } from '../data/types'
import { DEFAULT_FILTERS, filterStories } from '../map/filters'
import type { WindowKey } from '../map/filters'
import { MAP_NO_DATA, MAP_RAMPS } from '../theme'

/** The news the index map can draw over the countries: the types events confirm. */
export const NEWS_LAYERS = ['conflict', 'protest'] as const
export type NewsLayer = (typeof NEWS_LAYERS)[number]

/** The map's time windows; the index itself looks at 7 days. */
export const MAP_WINDOWS = ['24h', '3d', '7d'] as const satisfies readonly WindowKey[]
export type MapWindow = (typeof MAP_WINDOWS)[number]

/** Past this many stories the dots hide the countries. */
export const MAX_STORIES = 300

/** A probability from which the violence risk marks a country (docs/index-methodology.md). */
export const MARKED = 50

/** A country on the map: the number that colours it (0-100) and how it reads. */
export interface MapValue {
  country_iso3: string
  country_name: string
  iso_numeric: string | null
  value: number
  label: string
}

export type Ramp = keyof typeof MAP_RAMPS

/** No layer in the URL means all of them; an empty one means none. */
export function layersFromParam(param: string | null): NewsLayer[] {
  if (param === null) return [...NEWS_LAYERS]
  const chosen = param.split(',')
  return NEWS_LAYERS.filter((l) => chosen.includes(l))
}

export function layersToParam(layers: readonly NewsLayer[]): string | null {
  return layers.length === NEWS_LAYERS.length ? null : layers.join(',') || 'none'
}

/** The most covered stories of the chosen layers with a point, most covered first. */
export function mapStories(
  points: MapPoint[],
  layers: readonly NewsLayer[],
  window: MapWindow,
  anchor: number,
): PlacedPoint[] {
  const coloured = points.filter((p) => layers.some((l) => l === p.map_colour))
  const types = new Set(coloured.map((p) => p.news_type))
  const filters = { ...DEFAULT_FILTERS, window, topN: MAX_STORIES }
  return filterStories(coloured, filters, types, anchor).placed
}

/** The value of the country a shape draws, -1 without one. */
function valueOf(values: readonly MapValue[]): ExpressionSpecification | number {
  const byShape = new Map(values.flatMap((v) => (v.iso_numeric ? [[v.iso_numeric, v.value]] : [])))
  if (byShape.size === 0) return -1
  return ['match', ['get', 'iso'], ...[...byShape].flat(), -1] as unknown as ExpressionSpecification
}

export function countryFill(values: readonly MapValue[], ramp: Ramp): ExpressionSpecification {
  const colours = MAP_RAMPS[ramp]
  const stops = colours.flatMap((c, i) => [(i * 100) / (colours.length - 1), c])
  return [
    'let',
    'value',
    valueOf(values),
    [
      'case',
      ['<', ['var', 'value'], 0],
      MAP_NO_DATA,
      ['interpolate', ['linear'], ['var', 'value'], ...stops],
    ],
  ] as unknown as ExpressionSpecification
}

/** 1 for the countries at `MARKED` or more: the opacity of their outline. */
export function markedOpacity(values: readonly MapValue[]): ExpressionSpecification {
  return ['case', ['>=', valueOf(values), MARKED], 1, 0]
}
