import { useSyncExternalStore } from 'react'

/**
 * Phones, upright or on their side: the map fills the screen, its panel is a sheet and the
 * navigation sits at the bottom. The same queries are in styles.css ("phones"): change
 * them together.
 */
export const COMPACT = '(max-width: 767px), (max-height: 500px) and (pointer: coarse)'
/** A phone on its side: too low for a bottom sheet, so the panel takes the right side. */
export const SIDEWAYS = '(max-height: 500px) and (orientation: landscape)'

function useMedia(query: string): boolean {
  return useSyncExternalStore(
    (onChange) => {
      const media = window.matchMedia(query)
      media.addEventListener('change', onChange)
      return () => {
        media.removeEventListener('change', onChange)
      }
    },
    () => window.matchMedia(query).matches,
  )
}

export function useCompact(): boolean {
  return useMedia(COMPACT)
}

/** Only meaningful on a compact screen. */
export function useSideways(): boolean {
  return useMedia(SIDEWAYS)
}
