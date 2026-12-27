import { feature } from 'topojson-client'
import type { GeometryCollection, Topology } from 'topojson-specification'
import world from 'world-atlas/countries-50m.json'

type Ring = GeoJSON.Position[]
type Area = GeoJSON.MultiPolygon | GeoJSON.Polygon

/**
 * A ring that crosses the 180° meridian (Russia, Fiji) jumps from one side of the map to the
 * other, and its outline would cross it as a straight line. Unwrapped, it goes on past 180°,
 * where MapLibre draws the next copy of the world.
 */
export function unwrap(ring: Ring): Ring {
  let shift = 0
  let previous: number | null = null
  return ring.map(([lon = 0, lat = 0]) => {
    if (previous !== null && Math.abs(lon - previous) > 180) shift += lon < previous ? 360 : -360
    previous = lon
    return [lon + shift, lat]
  })
}

/** The area (in square degrees at the equator) and the centre of a ring. */
function centroid(ring: Ring): { area: number; at: [number, number] } {
  let twice = 0
  let x = 0
  let y = 0
  for (let i = 1; i < ring.length; i += 1) {
    const [x0 = 0, y0 = 0] = ring[i - 1] ?? []
    const [x1 = 0, y1 = 0] = ring[i] ?? []
    const cross = x0 * y1 - x1 * y0
    twice += cross
    x += (x0 + x1) * cross
    y += (y0 + y1) * cross
  }
  const at: [number, number] = [x / (3 * twice), y / (3 * twice)]
  return { area: Math.abs(twice / 2) * Math.cos((at[1] * Math.PI) / 180), at }
}

/** Where a country's name goes: the centre of its largest piece, and how large that is. */
export function labelPoint(geometry: Area): { area: number; at: [number, number] } | null {
  const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates
  let best: ReturnType<typeof labelPoint> = null
  for (const [outer] of polygons) {
    if (!outer) continue
    const piece = centroid(outer)
    if (Number.isFinite(piece.at[0]) && piece.area > (best?.area ?? 0)) best = piece
  }
  return best
}

const topology = world as unknown as Topology<{ countries: GeometryCollection<{ name: string }> }>

const countries = feature(topology, topology.objects.countries).features.flatMap((f) => {
  const { geometry } = f
  // Not Antarctica: it has no score.
  if (f.id === '010' || (geometry.type !== 'Polygon' && geometry.type !== 'MultiPolygon')) return []
  const unwrapped: Area =
    geometry.type === 'Polygon'
      ? { type: 'Polygon', coordinates: geometry.coordinates.map(unwrap) }
      : { type: 'MultiPolygon', coordinates: geometry.coordinates.map((p) => p.map(unwrap)) }
  return [{ iso: String(f.id ?? ''), name: f.properties.name, geometry: unwrapped }]
})

/** Natural Earth 1:50m countries (world-atlas), with their ISO 3166 numeric code. */
export const SHAPES: GeoJSON.FeatureCollection<Area, { iso: string }> = {
  type: 'FeatureCollection',
  features: countries.map(({ iso, geometry }) => ({
    type: 'Feature',
    geometry,
    properties: { iso },
  })),
}

/** On the whole world, the names of islands smaller than this (square degrees) are noise. */
const MIN_NAMED = 2

/** The countries' names, the largest first. */
export const NAMES: GeoJSON.FeatureCollection<GeoJSON.Point, { name: string; order: number }> = {
  type: 'FeatureCollection',
  features: countries.flatMap(({ name, geometry }) => {
    const label = labelPoint(geometry)
    if (!label || label.area < MIN_NAMED) return []
    return {
      type: 'Feature',
      geometry: { type: 'Point', coordinates: label.at },
      properties: { name, order: -label.area },
    }
  }),
}
