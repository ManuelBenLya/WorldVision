import type { GeoPrecision, MapPoint, PlacedPoint } from '../data/types'
import { hasPoint } from '../data/types'
import type { ColourBy, Colouring } from '../theme'
import { DEFAULT_COLOURED } from '../theme'

const HOUR = 3_600_000
const DAY = 24 * HOUR

export const WINDOWS = [
  { key: '1h', label: 'Last hour', ms: HOUR },
  { key: '6h', label: '6 hours', ms: 6 * HOUR },
  { key: '24h', label: '24 hours', ms: DAY },
  { key: '3d', label: '3 days', ms: 3 * DAY },
  { key: '7d', label: '7 days', ms: 7 * DAY },
] as const

export type WindowKey = (typeof WINDOWS)[number]['key']
export type MapView = 'stories' | 'density'

export const TOP_N = { min: 100, max: 5000, step: 50, default: 750 }

export interface MapFilters {
  window: WindowKey
  /** Selected news types; null means the default (every type). */
  types: string[] | null
  countries: string[]
  query: string
  topN: number
  includeCountryLevel: boolean
  view: MapView
  /** Which three news types colour the map (theme.ts); the rest are grey. */
  colourBy: ColourBy
  /** Types the topics view colours; null means the default (DEFAULT_COLOURED). */
  coloured: string[] | null
  blurImages: boolean
}

export const DEFAULT_FILTERS: MapFilters = {
  window: '24h',
  types: null,
  countries: [],
  query: '',
  topN: TOP_N.default,
  includeCountryLevel: false,
  view: 'stories',
  colourBy: 'topics',
  coloured: null,
  blurImages: false,
}

function list(value: string | null): string[] {
  return value ? value.split(',').filter(Boolean) : []
}

/** Filters live in the URL, so a view can be shared and survives a reload. */
export function filtersFromParams(params: URLSearchParams): MapFilters {
  const window = WINDOWS.find((w) => w.key === params.get('window'))?.key ?? DEFAULT_FILTERS.window
  const topN = Number(params.get('top'))
  return {
    window,
    types: params.has('type') ? list(params.get('type')) : null,
    countries: list(params.get('country')),
    query: params.get('q') ?? '',
    topN: Number.isInteger(topN) && topN >= TOP_N.min && topN <= TOP_N.max ? topN : TOP_N.default,
    includeCountryLevel: params.get('countryLevel') === '1',
    view: params.get('view') === 'density' ? 'density' : 'stories',
    colourBy: params.get('colour') === 'events' ? 'events' : 'topics',
    coloured: params.has('coloured') ? list(params.get('coloured')) : null,
    blurImages: params.get('blur') === '1',
  }
}

/** Writes the filters into `params`, leaving out defaults and keeping other keys. */
export function filtersToParams(filters: MapFilters, params: URLSearchParams): URLSearchParams {
  const next = new URLSearchParams(params)
  const set = (key: string, value: string | null) => {
    if (value === null) next.delete(key)
    else next.set(key, value)
  }
  set('window', filters.window === DEFAULT_FILTERS.window ? null : filters.window)
  set('type', filters.types === null ? null : filters.types.join(','))
  set('country', filters.countries.length ? filters.countries.join(',') : null)
  set('q', filters.query.trim() ? filters.query : null)
  set('top', filters.topN === TOP_N.default ? null : String(filters.topN))
  set('countryLevel', filters.includeCountryLevel ? '1' : null)
  set('view', filters.view === 'density' ? 'density' : null)
  set('colour', filters.colourBy === 'events' ? 'events' : null)
  set('coloured', filters.coloured === null ? null : filters.coloured.join(','))
  set('blur', filters.blurImages ? '1' : null)
  return next
}

/** How many filters are not at their default, the time window aside: it is always in view. */
export function activeFilters(filters: MapFilters): number {
  const { window } = DEFAULT_FILTERS
  return [...filtersToParams({ ...filters, window }, new URLSearchParams()).keys()].length
}

export function windowMs(key: WindowKey): number {
  return WINDOWS.find((w) => w.key === key)?.ms ?? DAY
}

/** The map_points partitions (UTC days of last_seen) that can hold stories of a window. */
export function daysInWindow(anchor: number, ms: number): Set<string> {
  const days = new Set<string>()
  for (let t = Math.floor((anchor - ms) / DAY) * DAY; t <= anchor; t += DAY) {
    days.add(new Date(t).toISOString().slice(0, 10))
  }
  return days
}

/** How the map colours stories under these filters. */
export function colouringOf(filters: MapFilters): Colouring {
  return { by: filters.colourBy, coloured: new Set(filters.coloured ?? DEFAULT_COLOURED) }
}

export function effectiveTypes(filters: MapFilters, available: string[]): Set<string> {
  return new Set(filters.types ?? available)
}

export interface Filtered {
  /** Every story passing the filters, in no particular order. */
  matching: MapPoint[]
  /** The top `topN` of them: what the lists show. */
  shown: MapPoint[]
  /** Those of `shown` with a point: what the globe draws (global stories have none). */
  placed: PlacedPoint[]
}

export function filterStories(
  points: MapPoint[],
  filters: MapFilters,
  types: Set<string>,
  anchor: number,
): Filtered {
  const start = anchor - windowMs(filters.window)
  const countries = new Set(filters.countries)
  const query = filters.query.trim().toLowerCase()
  const matching = points.filter(
    (p) =>
      p.last_seen >= start &&
      types.has(p.news_type) &&
      (countries.size === 0 || (p.country_iso3 !== null && countries.has(p.country_iso3))) &&
      (query === '' || p.title.toLowerCase().includes(query)) &&
      // GDELT's country-level places are vague guesses, hidden by default; a country the
      // LLM read in the headline is not.
      (filters.includeCountryLevel || p.geo_precision !== 'country' || p.geo_source === 'country'),
  )
  const shown = topStories(matching, filters.topN)
  return { matching, shown, placed: shown.filter(hasPoint) }
}

/**
 * A story's place by importance among the stories that match the filters: 1 for the most
 * important, ties sharing a place. Null when the story is not among them.
 */
export function importanceRank(
  storyId: string,
  importance: number,
  matching: MapPoint[],
): { position: number; of: number } | null {
  let above = 0
  let found = false
  for (const p of matching) {
    if (p.importance > importance) above += 1
    if (p.story_id === storyId) found = true
  }
  return found ? { position: above + 1, of: matching.length } : null
}

function byImportance(a: MapPoint, b: MapPoint): number {
  // Ties by id with a plain comparison: ids are lowercase hex, so it is the order
  // localeCompare gives, far faster.
  return (
    b.importance - a.importance || (a.story_id < b.story_id ? -1 : a.story_id > b.story_id ? 1 : 0)
  )
}

/**
 * The `n` most important stories, most important first (ties by id). A week holds about
 * 100k stories and the map shows a few thousand: only those at or above the n-th
 * importance, ties included, are sorted.
 */
export function topStories(stories: MapPoint[], n: number): MapPoint[] {
  let candidates = stories
  if (stories.length > n) {
    const importances = Float64Array.from(stories, (p) => p.importance).sort()
    const cutoff = importances[importances.length - n] ?? -Infinity
    candidates = stories.filter((p) => p.importance >= cutoff)
  }
  return candidates.toSorted(byImportance).slice(0, n)
}

const SPIRAL_STEP: Record<GeoPrecision, number> = { city: 0.03, region: 0.08, country: 0.15 }
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5))

/**
 * Where each story is drawn. GDELT places stories at city or country centroids, so many
 * share a coordinate: they are spread on a deterministic golden-angle spiral, most
 * important at the centre, so every one stays clickable. `shown` must be sorted by
 * importance (filterStories does).
 */
export function spiralPositions(shown: PlacedPoint[]): [number, number][] {
  const rankAt = new Map<string, number>()
  return shown.map((p) => {
    const key = `${p.lat},${p.lon}`
    const rank = rankAt.get(key) ?? 0
    rankAt.set(key, rank + 1)
    const radius = SPIRAL_STEP[p.geo_precision ?? 'city'] * Math.sqrt(rank)
    const angle = rank * GOLDEN_ANGLE
    const lat = Math.max(-85, Math.min(85, p.lat + radius * Math.sin(angle)))
    return [p.lon + radius * Math.cos(angle), lat]
  })
}

/** Marker radius in pixels: 3 to 11 by importance within what is shown (StoryMap draws the
 *  grey types smaller). */
export function radiusScale(shown: MapPoint[]): (importance: number) => number {
  let min = Infinity
  let max = -Infinity
  for (const p of shown) {
    min = Math.min(min, p.importance)
    max = Math.max(max, p.importance)
  }
  const spread = max - min || 1
  return (importance) => 3 + (8 * (importance - min)) / spread
}
