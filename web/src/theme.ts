/**
 * Colours of the reference palette (dataviz skill), validated with validate_palette.js
 * --pairs all: a map compares every colour against every other, so only 3 categorical
 * colours at a time pass on the globe (no 4-colour subset of the palette does). The news
 * map's two views stay within that by default: events (conflict, protests, cooperation) and
 * topics (politics, economy, culture). In the topics view the reader may colour more types:
 * past three, some pairs look alike and the legend says so.
 */

export type Mode = 'light' | 'dark'
export type Group = 'conflict' | 'protest' | 'cooperation' | 'other'

/** The eight categorical hues of the palette, light and dark steps. */
const HUES = {
  orange: { light: '#f47230', dark: '#e76624' },
  blue: { light: '#257de0', dark: '#338ced' },
  aqua: { light: '#00b894', dark: '#00a888' },
  yellow: { light: '#f2a600', dark: '#d28e05' },
  magenta: { light: '#ee7fac', dark: '#e24d8b' },
  green: { light: '#008a17', dark: '#0aac23' },
  violet: { light: '#6a4ce2', dark: '#9887ef' },
  red: { light: '#ec4647', dark: '#eb6263' },
} as const

export const GROUPS: Record<Group, { label: string; light: string; dark: string }> = {
  conflict: { label: 'Conflict (violence, coercion, threats)', ...HUES.orange },
  protest: { label: 'Protests', ...HUES.blue },
  cooperation: { label: 'Cooperation and diplomacy', ...HUES.aqua },
  other: { label: 'Statements and verbal tension', light: '#8a8a8a', dark: '#7a7a7a' },
}

/**
 * Map stories have a news type (ref_news_types, ADR-0011). The order is the seed's.
 */
export const NEWS_TYPE_ORDER = [
  'conflict',
  'protest',
  'cooperation',
  'politics',
  'economy',
  'crime_justice',
  'disasters',
  'health',
  'science_tech',
  'environment',
  'sport',
  'culture',
  'society',
  'other',
  'unclassified',
]

export type ColourBy = 'topics' | 'events'

/** How the map colours stories: the view, and in the topics view the types it colours. */
export interface Colouring {
  by: ColourBy
  coloured: ReadonlySet<string>
}

/** Map key of a story: a news type with a mark, or 'other' for grey. */
export type MapGroup = string

/**
 * Every news type that can be coloured has a fixed mark, so a type keeps its colour
 * whatever else is selected. The palette has eight hues and there are thirteen types: the
 * eight most frequent are filled dots, the five least frequent are rings of a hue already
 * used by an unrelated type (composite encoding, not new hues). The events types keep the
 * colours of the events view.
 */
export const TYPE_MARKS: Record<string, { light: string; dark: string; hollow: boolean }> = {
  conflict: { ...HUES.orange, hollow: false },
  protest: { ...HUES.blue, hollow: false },
  cooperation: { ...HUES.aqua, hollow: false },
  politics: { ...HUES.yellow, hollow: false },
  economy: { ...HUES.violet, hollow: false },
  culture: { ...HUES.magenta, hollow: false },
  crime_justice: { ...HUES.red, hollow: false },
  society: { ...HUES.green, hollow: false },
  science_tech: { ...HUES.blue, hollow: true },
  health: { ...HUES.aqua, hollow: true },
  disasters: { ...HUES.red, hollow: true },
  environment: { ...HUES.green, hollow: true },
  sport: { ...HUES.violet, hollow: true },
}

/** What the topics view colours until the reader picks: three types, which pass together. */
export const DEFAULT_COLOURED = ['politics', 'economy', 'culture']

/** Past this many colours at once, some pairs look alike on the globe. */
export const MAX_DISTINCT_COLOURS = 3

export function hasMark(type: string): boolean {
  return Object.hasOwn(TYPE_MARKS, type)
}

/**
 * A story's key in a view. Events: its type when its events confirm it (`map_colour`).
 * Topics: its type when the reader colours it. Anything else is grey ('other').
 */
export function storyGroup(
  story: { news_type: string; map_colour: Exclude<Group, 'other'> | null },
  colouring: Colouring,
): MapGroup {
  if (colouring.by === 'events') return story.map_colour ?? 'other'
  const type = story.news_type
  return colouring.coloured.has(type) && hasMark(type) ? type : 'other'
}

/** The legend's keys, in the seed's order, grey last. */
export function legendGroups(colouring: Colouring): MapGroup[] {
  const keys =
    colouring.by === 'events'
      ? (['conflict', 'protest', 'cooperation'] as string[])
      : NEWS_TYPE_ORDER.filter((t) => colouring.coloured.has(t) && hasMark(t))
  return [...keys, 'other']
}

/** The type's name, flagged when the LLM read a coloured type its events do not confirm. */
export function storyTypeLabel(story: {
  news_type: string
  news_type_name: string
  map_colour: string | null
}): string {
  const coloured = ['conflict', 'protest', 'cooperation'].includes(story.news_type)
  return coloured && story.map_colour === null
    ? `${story.news_type_name} (unconfirmed)`
    : story.news_type_name
}

/** On the map the grey stories are the other news types, not the statements of the event
 *  charts. Topic names come from the data (`news_type_name`). */
export function mapGroupLabel(
  group: MapGroup,
  colouring: Colouring,
  names: ReadonlyMap<string, string>,
): string {
  if (group === 'other') return 'Other news types'
  if (colouring.by === 'events' && group in GROUPS) return GROUPS[group as Group].label
  return names.get(group) ?? group
}

export function groupColor(group: MapGroup, mode: Mode): string {
  return hasMark(group) ? (TYPE_MARKS[group]?.[mode] ?? GROUPS.other[mode]) : GROUPS.other[mode]
}

/** A ring instead of a filled dot: the five least frequent types. */
export function isHollow(group: MapGroup): boolean {
  return hasMark(group) && (TYPE_MARKS[group]?.hollow ?? false)
}

/**
 * The news map is always dark, a globe in space, whatever the page theme: it draws its
 * stories in the dark-mode colours. The three categorical colours pass every check of
 * validate_palette.js --mode dark --pairs all on both `ocean` and `land`; grey keeps 3:1.
 */
export const MAP_MODE: Mode = 'dark'
export const SPACE = {
  /** Behind the globe. */
  void: '#03060c',
  ocean: '#0b1220',
  land: '#16233a',
  border: '#2d4468',
  label: '#7d8ca3',
  /** Names over the index map's colours: 4.5:1 on all of `MAP_RAMPS.risk`. */
  labelOnColour: '#c9d3e2',
  oceanLabel: '#3b4d6b',
  ink: '#e6edf7',
} as const

/**
 * The index map's countries, low to high: from the land's navy to a red or a blue dark
 * enough for the names and the stories' dots over them. Red is only for the violence risk,
 * the one score that speaks of deaths; the scores from the news keep the charts' blue.
 */
export const MAP_RAMPS = {
  risk: ['#1b2740', '#3a2536', '#5c1f2b', '#7f1d24', '#a3201f'],
  news: ['#1b2740', '#1f3a66', '#23508f', '#2966b5', '#3079d4'],
} as const
/** The outline of the countries at 50% or more. */
export const MAP_MARK = '#ff6b5e'
export const MAP_NO_DATA = '#3b3b3b'

/** The cards the charts sit on (--surface in styles.css): the dark one is the globe's navy,
 *  and the eight hues pass validate_palette.js --mode dark on it. */
export const SURFACE: Record<Mode, string> = { light: '#ffffff', dark: '#101a2b' }
/** Neutral, unlike the blue ramp's low end. */
export const NO_DATA: Record<Mode, string> = { light: '#e4e4e4', dark: '#3b3b3b' }

/** Sequential blue ramp, 100 → 700. */
export const SEQUENTIAL_BLUE = [
  '#cce3fd',
  '#9dc8f7',
  '#6aabf1',
  '#338ced',
  '#2370cd',
  '#1757ac',
  '#0e3d7e',
]

/** The sequential ramp of a mode, low → high. On dark the anchor flips: low values recede
 *  into the dark surface and high values are the lightest. */
export function sequentialRamp(mode: Mode): string[] {
  return mode === 'dark' ? [...SEQUENTIAL_BLUE].reverse() : SEQUENTIAL_BLUE
}

/**
 * Line colours, in the palette's slot order: blue, orange, aqua, yellow, magenta, green,
 * violet, red. Lines are validated on adjacent pairs, which holds only when the slots are
 * taken in this order without gaps (orange and yellow side by side fail the
 * normal-vision floor), so a chart takes the first n.
 */
export const LINE_SLOTS: readonly { light: string; dark: string }[] = [
  HUES.blue,
  HUES.orange,
  HUES.aqua,
  HUES.yellow,
  HUES.magenta,
  HUES.green,
  HUES.violet,
  HUES.red,
]

/** The single-series bar colour of each mode. */
export const BAR: Record<Mode, string> = { light: '#2370cd', dark: '#338ced' }

/** Blue/red poles with a neutral grey midpoint. */
export const DIVERGING_RED_BLUE: Record<Mode, [string, string, string]> = {
  light: ['#dc3c3d', '#efefef', '#257de0'],
  dark: ['#eb6263', '#383838', '#338ced'],
}
