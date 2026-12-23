/**
 * What is open over the map (a list, the chat, a story, the filters), kept in the history
 * entry's state so that a phone's Back button closes the top one instead of leaving the
 * site. A phone pushes an entry for each layer it opens; a wide screen, where the layers
 * share the page with the map, only replaces the current one, as filters do.
 *
 * The open story itself is in the URL (`?story=`), so a link can open one.
 */

export type Side = 'global' | 'ask'
export type Layer = Side | 'story' | 'filters'

export interface OpenLayer {
  layer: Layer
  /** The history entries that going back over this layer undoes: 0 when it has none. */
  entries: number
}

const LAYERS = new Set<unknown>(['global', 'ask', 'story', 'filters'])
const isSide = (open: OpenLayer) => open.layer === 'global' || open.layer === 'ask'

function isOpenLayer(value: unknown): value is OpenLayer {
  const open = value as Partial<OpenLayer> | null
  return typeof open === 'object' && LAYERS.has(open?.layer) && Number.isInteger(open?.entries)
}

/**
 * The layers in a history entry's state, which may hold anything, made to agree with the
 * URL: a story opened by a link has no entry of its own.
 */
export function layersOf(state: unknown, hasStory: boolean): OpenLayer[] {
  const stored = (state as { layers?: unknown } | null)?.layers
  const layers = Array.isArray(stored) ? stored.filter(isOpenLayer) : []
  if (!hasStory) return layers.filter((open) => open.layer !== 'story')
  if (layers.some((open) => open.layer === 'story')) return layers
  return [...layers.filter(isSide), { layer: 'story', entries: 0 }]
}

/** The list or chat in the panel, under the story if one is open; null for the top stories. */
export function sideOf(layers: OpenLayer[]): Side | null {
  const layer = layers.find(isSide)?.layer
  return layer === 'global' || layer === 'ask' ? layer : null
}

/**
 * Opens a layer over those it can sit on and in place of the others: the filters sit on
 * anything, a story on a list, a list on nothing. `push` asks for a new history entry; a
 * layer that takes the place of others takes over their entries instead.
 */
export function opened(
  layers: OpenLayer[],
  layer: Layer,
  compact: boolean,
): { layers: OpenLayer[]; push: boolean } {
  const under = layer === 'filters' ? layers : layer === 'story' ? layers.filter(isSide) : []
  const taken = entriesOf(layers) - entriesOf(under)
  const push = compact && taken === 0
  return { layers: [...under, { layer, entries: push ? 1 : taken }], push }
}

/**
 * Closes a layer and whatever is over it. `back` is how many history entries to go back;
 * at 0 (a shared link, a wide screen) the current entry takes the remaining layers.
 */
export function closed(layers: OpenLayer[], layer: Layer): { layers: OpenLayer[]; back: number } {
  const at = layers.findIndex((open) => open.layer === layer)
  const rest = at === -1 ? layers : layers.slice(0, at)
  return { layers: rest, back: entriesOf(layers) - entriesOf(rest) }
}

export function entriesOf(layers: OpenLayer[]): number {
  return layers.reduce((sum, open) => sum + open.entries, 0)
}
