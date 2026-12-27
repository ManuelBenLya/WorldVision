import type {
  LayerSpecification,
  LightSpecification,
  ProjectionSpecification,
  SkySpecification,
  StyleSpecification,
} from 'maplibre-gl'
import { SPACE } from '../theme'

/**
 * The news map's basemap: a dark globe in space. CARTO's keyless dark vector style
 * (OpenStreetMap data) is cut down to land, sea, country borders and a few place names, and
 * recoloured: 95 layers become about a dozen, so tiles parse and draw far less.
 * VITE_BASEMAP=none draws the bare globe instead: the end-to-end tests run offline.
 */
export const CARTO_DARK = 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json'

export const GLOBE: ProjectionSpecification = { type: 'globe' }

/** The atmosphere's glow around the globe, fading out as the camera nears the ground. */
export const SKY: SkySpecification = {
  'atmosphere-blend': ['interpolate', ['linear'], ['zoom'], 0, 1, 4, 0.8, 7, 0],
}

/**
 * The sun low behind the globe, up and to the left: a thin rim of atmosphere lights up and
 * the disc stays dark. A sun in front would wash the whole disc out (MapLibre's atmosphere
 * covers it too) and dim the stories' contrast.
 */
export const LIGHT: LightSpecification = { anchor: 'viewport', position: [1.15, 210, 20] }

/** Labels CARTO's style places on its `places` and `water` layers that the globe keeps. */
const PLACE_LABELS = new Set([
  'place_country_1',
  'place_country_2',
  'place_city_dot_r2',
  'place_city_dot_r4',
  'place_city_r5',
  'place_city_r6',
  'place_town',
])
const SEA_LABELS = new Set(['watername_ocean', 'watername_sea'])
const BORDERS = new Set(['boundary_country_inner'])

const borderWidth = ['interpolate', ['linear'], ['zoom'], 1, 0.4, 5, 0.8, 10, 1.6]

function recolour(layer: LayerSpecification): LayerSpecification | null {
  const sourceLayer = 'source-layer' in layer ? layer['source-layer'] : undefined
  if (layer.type === 'background') {
    return { ...layer, paint: { 'background-color': SPACE.land } }
  }
  // Water by kind rather than by name: if CARTO renames a layer, the globe still has seas.
  if (layer.type === 'fill' && sourceLayer === 'water' && layer.id !== 'water_shadow') {
    return { ...layer, paint: { 'fill-color': SPACE.ocean, 'fill-antialias': false } }
  }
  if (layer.type === 'line' && BORDERS.has(layer.id)) {
    return {
      ...layer,
      paint: { 'line-color': SPACE.border, 'line-width': borderWidth } as typeof layer.paint,
    }
  }
  if (layer.type === 'symbol' && (PLACE_LABELS.has(layer.id) || SEA_LABELS.has(layer.id))) {
    const sea = SEA_LABELS.has(layer.id)
    return {
      ...layer,
      paint: {
        ...layer.paint,
        'text-color': sea ? SPACE.oceanLabel : SPACE.label,
        'text-halo-color': sea ? SPACE.ocean : SPACE.land,
        'text-halo-width': 1,
        'text-halo-blur': 0,
        ...(layer.paint && 'icon-color' in layer.paint ? { 'icon-color': SPACE.label } : {}),
      },
    }
  }
  return null
}

/** CARTO's dark style, cut down and recoloured into a globe (a `transformStyle` function). */
export function spaceStyle(
  _previous: StyleSpecification | undefined,
  next: StyleSpecification,
): StyleSpecification {
  return {
    ...next,
    projection: GLOBE,
    sky: SKY,
    light: LIGHT,
    layers: next.layers.map(recolour).filter((layer) => layer !== null),
  }
}

/** The bare globe, without tiles or labels. */
export const OFFLINE_STYLE: StyleSpecification = {
  version: 8,
  projection: GLOBE,
  sky: SKY,
  light: LIGHT,
  sources: {},
  layers: [{ id: 'background', type: 'background', paint: { 'background-color': SPACE.land } }],
}

/** The font of the country names in CARTO's style. */
export const MAP_FONT = ['Montserrat SemiBold', 'Open Sans Bold', 'Noto Sans Regular']

/** The bare map of the index page: sea, on which the page draws the countries. */
export const FLAT_OFFLINE_STYLE: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: 'background', type: 'background', paint: { 'background-color': SPACE.ocean } }],
}

/**
 * The same style flat, for the index page's map, which draws the countries and their borders
 * itself: names bright enough to read over the colours, and smooth coasts.
 */
export function flatStyle(
  previous: StyleSpecification | undefined,
  next: StyleSpecification,
): StyleSpecification {
  // The bare map has nothing to recolour.
  if (Object.keys(next.sources).length === 0) return next
  const { layers, version, sources, glyphs, sprite } = spaceStyle(previous, next)
  return {
    version,
    sources,
    ...(glyphs && { glyphs }),
    ...(sprite && { sprite }),
    layers: layers.flatMap((layer): LayerSpecification[] => {
      if (layer.type === 'line') return []
      // The page draws the land: what is not a country yet is sea, also before the tiles.
      if (layer.type === 'background') {
        return [{ ...layer, paint: { 'background-color': SPACE.ocean } }]
      }
      if (layer.type === 'fill') {
        return [{ ...layer, paint: { ...layer.paint, 'fill-antialias': true } }]
      }
      if (layer.type !== 'symbol' || SEA_LABELS.has(layer.id)) return [layer]
      return [
        {
          ...layer,
          paint: { ...layer.paint, 'text-color': SPACE.labelOnColour },
        },
      ]
    }),
  }
}

export function basemapStyle(offline = OFFLINE_STYLE): string | StyleSpecification {
  return import.meta.env.VITE_BASEMAP === 'none' ? offline : CARTO_DARK
}
