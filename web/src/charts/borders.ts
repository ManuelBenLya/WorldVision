import { feature, mergeArcs } from 'topojson-client'
import type { GeometryCollection, MultiPolygon, Topology } from 'topojson-specification'

export type CountryFeature = GeoJSON.Feature<
  GeoJSON.MultiPolygon | GeoJSON.Polygon,
  { name: string }
>
type World = Topology<{ countries: GeometryCollection<{ name: string }> }>

const RUSSIA = '643'
const UKRAINE = '804'
const ANTARCTICA = '010'

/** Whether a piece of a country is the Crimean peninsula, by the box around it. */
function isCrimea(piece: GeoJSON.Position[][]): boolean {
  return (piece[0] ?? []).every(
    ([lon = 0, lat = 0]) => lon > 32 && lon < 37 && lat > 44 && lat < 46.5,
  )
}

/**
 * The countries of a world-atlas file, without Antarctica, which has no data. Natural Earth
 * draws who controls the ground, so it gives Crimea to Russia: here it is Ukraine's, as the
 * UN recognises and as UCDP and GDELT count what happens there.
 */
export function countryFeatures(atlas: unknown): CountryFeature[] {
  const world = atlas as World
  const { geometries } = world.objects.countries
  const russia = geometries.find((g) => g.id === RUSSIA)
  const ukraine = geometries.find((g) => g.id === UKRAINE)
  const changed = new Map<unknown, GeoJSON.MultiPolygon | GeoJSON.Polygon>()

  if (russia?.type === 'MultiPolygon' && ukraine && ukraine.type !== 'GeometryCollection') {
    const { coordinates } = feature(world, russia as MultiPolygon).geometry
    const crimea = coordinates.findIndex(isCrimea)
    const arcs = russia.arcs[crimea]
    if (arcs) {
      changed.set(RUSSIA, {
        type: 'MultiPolygon',
        coordinates: coordinates.filter((_, i) => i !== crimea),
      })
      // Merged by their shared border, so no line is left between them.
      const merged = mergeArcs(world, [ukraine, { type: 'Polygon', arcs }] as never)
      changed.set(UKRAINE, feature(world, merged).geometry)
    }
  }
  return feature(world, world.objects.countries).features.flatMap((f): CountryFeature[] => {
    const geometry = changed.get(f.id) ?? f.geometry
    if (f.id === ANTARCTICA) return []
    if (geometry.type !== 'Polygon' && geometry.type !== 'MultiPolygon') return []
    return [{ ...f, geometry }]
  })
}
