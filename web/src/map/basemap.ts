import type { StyleSpecification } from 'maplibre-gl'
import type { Mode } from '../theme'
import { SURFACE } from '../theme'

/**
 * CARTO's keyless vector basemaps (OpenStreetMap data), the same the first app used.
 * VITE_BASEMAP=none draws a plain background instead: the end-to-end tests run offline.
 */
const CARTO: Record<Mode, string> = {
  light: 'https://basemaps.cartocdn.com/gl/positron-gl-style/style.json',
  dark: 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json',
}

export function basemapStyle(mode: Mode): string | StyleSpecification {
  if (import.meta.env.VITE_BASEMAP === 'none') {
    return {
      version: 8,
      sources: {},
      layers: [
        { id: 'background', type: 'background', paint: { 'background-color': SURFACE[mode] } },
      ],
    }
  }
  return CARTO[mode]
}
