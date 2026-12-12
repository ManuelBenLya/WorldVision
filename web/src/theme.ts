/**
 * Colours of the reference palette (dataviz skill), validated with validate_palette.js
 * --pairs all: a map compares every colour against every other, so it shows 3 categorical
 * colours at a time plus grey (no 4-colour subset of the palette passes on the globe). The
 * news map has two views of 3 colours that share no hue, so a colour always names the same
 * type: events (conflict, protests, cooperation) and topics (politics, economy, culture).
 * Do not add a 4th hue to either.
 */

export type Mode = 'light' | 'dark'
export type Group = 'conflict' | 'protest' | 'cooperation' | 'other'

export const GROUPS: Record<Group, { label: string; light: string; dark: string }> = {
  conflict: { label: 'Conflict (violence, coercion, threats)', light: '#f47230', dark: '#e76624' },
  protest: { label: 'Protests', light: '#257de0', dark: '#338ced' },
  cooperation: { label: 'Cooperation and diplomacy', light: '#00b894', dark: '#00a888' },
  other: { label: 'Statements and verbal tension', light: '#8a8a8a', dark: '#7a7a7a' },
}

export const GROUP_ORDER: Group[] = ['conflict', 'protest', 'cooperation', 'other']

/**
 * Map stories have a news type (ref_news_types, ADR-0011): three colour the map, the
 * others are grey and named. The order is the seed's.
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

/**
 * The news map's second view colours the most frequent grey types (a third of the labelled
 * stories are politics). The list is fixed, not ranked per window: a colour follows its type.
 */
export type TopicGroup = 'politics' | 'economy' | 'culture'
export type MapGroup = Group | TopicGroup
export type ColourBy = 'topics' | 'events'

export const TOPIC_GROUPS: Record<TopicGroup, { label: string; light: string; dark: string }> = {
  politics: { label: 'Politics', light: '#f2a600', dark: '#d28e05' },
  economy: { label: 'Economy', light: '#6a4ce2', dark: '#9887ef' },
  culture: { label: 'Culture and entertainment', light: '#ee7fac', dark: '#e24d8b' },
}

export const MAP_GROUP_ORDER: Record<ColourBy, MapGroup[]> = {
  topics: ['politics', 'economy', 'culture', 'other'],
  events: ['conflict', 'protest', 'cooperation', 'other'],
}

function isTopic(type: string): type is TopicGroup {
  return Object.hasOwn(TOPIC_GROUPS, type)
}

/**
 * A story's colour in a view. Events: its type when its events confirm it (`map_colour`).
 * Topics: its type when it is one of the three. Anything else is grey.
 */
export function storyGroup(
  story: { news_type: string; map_colour: Exclude<Group, 'other'> | null },
  by: ColourBy,
): MapGroup {
  if (by === 'events') return story.map_colour ?? 'other'
  return isTopic(story.news_type) ? story.news_type : 'other'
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
 *  charts. */
export function mapGroupLabel(group: MapGroup): string {
  if (group === 'other') return 'Other news types'
  return isTopic(group) ? TOPIC_GROUPS[group].label : GROUPS[group].label
}

export function groupColor(group: MapGroup, mode: Mode): string {
  return isTopic(group) ? TOPIC_GROUPS[group][mode] : GROUPS[group][mode]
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
  oceanLabel: '#3b4d6b',
  ink: '#e6edf7',
} as const

export const SURFACE: Record<Mode, string> = { light: '#ffffff', dark: '#191919' }
export const INK: Record<Mode, string> = { light: '#191919', dark: '#efefef' }
export const NO_DATA: Record<Mode, string> = { light: '#efefef', dark: '#383838' }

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

/** The single-series bar colour of each mode. */
export const BAR: Record<Mode, string> = { light: '#2370cd', dark: '#338ced' }

/** Blue/red poles with a neutral grey midpoint. */
export const DIVERGING_RED_BLUE: Record<Mode, [string, string, string]> = {
  light: ['#dc3c3d', '#efefef', '#257de0'],
  dark: ['#eb6263', '#383838', '#338ced'],
}
