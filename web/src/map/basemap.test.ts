import type { LayerSpecification, StyleSpecification } from 'maplibre-gl'
import { describe, expect, it } from 'vitest'
import { SPACE } from '../theme'
import {
  FLAT_OFFLINE_STYLE,
  flatStyle,
  GLOBE,
  LIGHT,
  OFFLINE_STYLE,
  SKY,
  spaceStyle,
} from './basemap'

const tiles = { type: 'vector', url: 'https://example.invalid/tiles.json' } as const

function layer(id: string, type: string, sourceLayer?: string): LayerSpecification {
  return {
    id,
    type,
    ...(sourceLayer ? { source: 'carto', 'source-layer': sourceLayer } : {}),
    paint: type === 'symbol' ? { 'text-color': '#ffffff' } : {},
  } as LayerSpecification
}

// The shape of CARTO's dark-matter style: one layer of each kind it has.
const carto: StyleSpecification = {
  version: 8,
  sources: { carto: tiles },
  layers: [
    layer('background', 'background'),
    layer('landcover', 'fill', 'landuse'),
    layer('water', 'fill', 'water'),
    layer('water_shadow', 'fill', 'water'),
    layer('lake_renamed', 'fill', 'water'),
    layer('waterway', 'line', 'water'),
    layer('boundary_state', 'line', 'boundaries'),
    layer('boundary_country_inner', 'line', 'boundaries'),
    layer('road_motorway', 'line', 'roads'),
    layer('building', 'fill', 'buildings'),
    layer('watername_ocean', 'symbol', 'water'),
    layer('place_country_1', 'symbol', 'places'),
    layer('place_villages', 'symbol', 'places'),
    layer('poi_park', 'symbol', 'pois'),
    layer('roadname_major', 'symbol', 'roads'),
  ],
}

describe('spaceStyle', () => {
  const style = spaceStyle(undefined, carto)
  const byId = new Map(style.layers.map((l) => [l.id, l]))

  it('keeps land, seas, country borders and a few names', () => {
    expect([...byId.keys()]).toEqual([
      'background',
      'water',
      'lake_renamed',
      'boundary_country_inner',
      'watername_ocean',
      'place_country_1',
    ])
  })

  it('recolours them in the space palette', () => {
    expect(byId.get('background')?.paint).toEqual({ 'background-color': SPACE.land })
    expect(byId.get('lake_renamed')?.paint).toMatchObject({ 'fill-color': SPACE.ocean })
    expect(byId.get('boundary_country_inner')?.paint).toMatchObject({
      'line-color': SPACE.border,
    })
    expect(byId.get('place_country_1')?.paint).toMatchObject({
      'text-color': SPACE.label,
      'text-halo-color': SPACE.land,
    })
    expect(byId.get('watername_ocean')?.paint).toMatchObject({ 'text-color': SPACE.oceanLabel })
  })

  it('draws a globe with an atmosphere and keeps the sources', () => {
    expect(style.projection).toEqual(GLOBE)
    expect(style.sky).toEqual(SKY)
    expect(style.light).toEqual(LIGHT)
    expect(style.sources).toBe(carto.sources)
  })

  it('leaves the fetched style untouched', () => {
    expect(carto.layers).toHaveLength(15)
    expect(carto.projection).toBeUndefined()
  })
})

describe('OFFLINE_STYLE', () => {
  it('is the bare globe', () => {
    expect(OFFLINE_STYLE.projection).toEqual(GLOBE)
    expect(OFFLINE_STYLE.layers.map((l) => l.type)).toEqual(['background'])
  })
})

describe('the flat style of the index page', () => {
  const flat = flatStyle(undefined, carto)

  it('is a flat map without borders, which the page draws itself', () => {
    expect(flat.projection).toBeUndefined()
    expect(flat.sky).toBeUndefined()
    expect(flat.layers.some((l) => l.type === 'line')).toBe(false)
  })

  it('keeps the water, which cuts the countries at the coast', () => {
    expect(flat.layers.find((l) => l.type === 'fill')?.id).toBe('water')
  })

  it('is sea where no country is drawn, also before the tiles arrive', () => {
    expect(flat.layers[0]).toMatchObject({ paint: { 'background-color': SPACE.ocean } })
  })

  it('leaves the bare style as it is', () => {
    expect(flatStyle(undefined, FLAT_OFFLINE_STYLE)).toBe(FLAT_OFFLINE_STYLE)
  })
})
