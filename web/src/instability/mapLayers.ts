import type { ExpressionSpecification } from 'maplibre-gl'
import type { CountryIndex, MapPoint, PlacedPoint } from '../data/types'
import { fmtInt } from '../format'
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

interface MapCountry {
  country_iso3: string
  country_name: string
  iso_numeric: string | null
}

/** A country on the map: the number that colours it (0-100) and what its label says. */
export interface MapValue extends MapCountry {
  value: number
  lines: string[]
}

/** What can colour the countries by their news: the whole escalation score or one of its
 *  pillars. The first is the default. */
export const SCORE_PARTS = [
  { value: 'total', label: 'Total', score: 'escalation_score' },
  { value: 'conflict', label: 'Conflict', score: 'conflict_pillar' },
  { value: 'protest', label: 'Protests', score: 'protest_pillar' },
  { value: 'sentiment', label: 'Sentiment', score: 'sentiment_pillar' },
] as const
export type ScorePart = (typeof SCORE_PARTS)[number]

export function partFromParam(param: string | null): ScorePart {
  return SCORE_PARTS.find((p) => p.value === param) ?? SCORE_PARTS[0]
}

/** The countries with an escalation score, coloured by one part of it. Their labels have
 *  them all: a total does not say what raised it. */
export function escalationValues(
  rows: readonly (MapCountry & Pick<CountryIndex, ScorePart['score']>)[],
  part: ScorePart,
): MapValue[] {
  return rows.flatMap((r) => {
    if (r.escalation_score === null) return []
    const pillars = SCORE_PARTS.slice(1).map((p) => `${p.label} ${fmtInt(r[p.score] ?? 0)}`)
    return {
      country_iso3: r.country_iso3,
      country_name: r.country_name,
      iso_numeric: r.iso_numeric,
      value: r[part.score] ?? 0,
      lines: [`Escalation: ${fmtInt(r.escalation_score)}`, pillars.join(' · ')],
    }
  })
}

export type Ramp = keyof typeof MAP_RAMPS

/** The layers a list's map starts with: none over the violence risk, which uses no news. */
const startLayers = (risk: boolean): readonly NewsLayer[] => (risk ? [] : NEWS_LAYERS)

/** No layer in the URL means the ones the map starts with; an empty one means none. */
export function layersFromParam(param: string | null, risk: boolean): NewsLayer[] {
  if (param === null) return [...startLayers(risk)]
  const chosen = param.split(',')
  return NEWS_LAYERS.filter((l) => chosen.includes(l))
}

export function layersToParam(layers: readonly NewsLayer[], risk: boolean): string | null {
  return layers.length === startLayers(risk).length ? null : layers.join(',') || 'none'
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
