/**
 * Colours of the reference palette (dataviz skill), validated with validate_palette.js
 * --pairs all: a map compares every colour against every other, so there are 3 categorical
 * colours (conflict, protests, cooperation) plus grey. Do not add a 4th hue.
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

export const CATEGORY_GROUP: Record<string, Group> = {
  armed_violence: 'conflict',
  coercion: 'conflict',
  threats: 'conflict',
  protest: 'protest',
  diplomacy: 'cooperation',
  material_cooperation: 'cooperation',
  concessions: 'cooperation',
  statements: 'other',
  verbal_tension: 'other',
  // Map stories whose headline and actors back none of their events (ADR-0008).
  other_news: 'other',
}

/** Hidden from the map by default: stories whose headline and actors back none of their
 *  events (company news, weather, crime, statements). */
export const NOISY_CATEGORIES = ['other_news']

/** On the map the grey stories are other news, not the statements of the event charts. */
export function mapGroupLabel(group: Group): string {
  return group === 'other' ? 'Other news' : GROUPS[group].label
}

export function categoryGroup(categoryKey: string | null): Group {
  return (categoryKey && CATEGORY_GROUP[categoryKey]) || 'other'
}

export function groupColor(group: Group, mode: Mode): string {
  return GROUPS[group][mode]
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
