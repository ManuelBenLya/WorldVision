import type { Side } from './layers'

/** How high the phone's sheet stands over the map. */
export type Snap = 'peek' | 'half' | 'full'
export const SNAPS: readonly Snap[] = ['peek', 'half', 'full']

/** Room for the sheet's handle and the first story. */
const PEEK = 124
/** At its highest, the sheet leaves the time window and the filters button in reach. */
const FULL_GAP = 60
/** The buttons over the map, two rows of them. */
const CONTROLS = 104
/** Share of the width the panel takes on a phone on its side (styles.css, .sheet). */
const SIDE_SHARE = 0.44

export const SNAP_CSS: Record<Snap, string> = {
  peek: `${PEEK}px`,
  half: '50%',
  full: `calc(100% - ${FULL_GAP}px)`,
}

export function snapHeight(snap: Snap, available: number): number {
  if (snap === 'peek') return PEEK
  return snap === 'half' ? available / 2 : available - FULL_GAP
}

/** Pixels per millisecond past which letting go is a flick to the next height. */
const FLICK = 0.4

/** Where a dragged sheet settles. `velocity` is in px/ms, positive upwards. */
export function settle(height: number, velocity: number, available: number): Snap {
  const heights = SNAPS.map((snap) => ({ snap, height: snapHeight(snap, available) }))
  if (velocity > FLICK) return heights.find((s) => s.height > height)?.snap ?? 'full'
  if (velocity < -FLICK) return heights.findLast((s) => s.height < height)?.snap ?? 'peek'
  return heights.reduce((best, s) =>
    Math.abs(s.height - height) < Math.abs(best.height - height) ? s : best,
  ).snap
}

/** The part of the map under the panel and the buttons: the camera looks at the rest. */
export interface Cover {
  top: number
  bottom: number
  left: number
  right: number
}

export function mapCover(snap: Snap, sideways: boolean, width: number, height: number): Cover {
  if (sideways) return { top: 0, bottom: 0, left: 0, right: width * SIDE_SHARE }
  // A full sheet hides the globe: it stays where the half sheet left it.
  const bottom = snapHeight(snap === 'full' ? 'half' : snap, height)
  return { top: Math.min(CONTROLS, height / 4), bottom, left: 0, right: 0 }
}

/** What the sheet shows: a story, or the list it was opened from. */
export type SheetView = 'top' | 'story' | Side

export interface SheetState {
  view: SheetView
  snap: Snap
  /** Where the sheet stood before the open story, to go back to. */
  before: { view: SheetView; snap: Snap } | null
}

/** The chat needs the room (answers, and the keyboard); lists leave half the globe. */
const RESTING: Record<SheetView, Snap> = { top: 'peek', story: 'half', global: 'half', ask: 'full' }

export function initialSheet(view: SheetView): SheetState {
  return { view, snap: RESTING[view], before: null }
}

/** The sheet when what it shows changes: closing a story gives the list its height back. */
export function showing(state: SheetState, view: SheetView): SheetState {
  if (view === 'story') {
    return { view, snap: RESTING.story, before: { view: state.view, snap: state.snap } }
  }
  return {
    view,
    snap: state.before?.view === view ? state.before.snap : RESTING[view],
    before: null,
  }
}
