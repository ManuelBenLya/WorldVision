import { describe, expect, it } from 'vitest'
import coarse from 'world-atlas/countries-110m.json'
import fine from 'world-atlas/countries-50m.json'
import type { CountryFeature } from './borders'
import { countryFeatures } from './borders'

type Point = [number, number]

function holds({ geometry }: CountryFeature, [x, y]: Point): boolean {
  const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates
  return polygons.some(([ring = []]) => {
    let inside = false
    ring.forEach(([x1 = 0, y1 = 0], i) => {
      const [x0 = 0, y0 = 0] = ring.at(i - 1) ?? []
      if (y1 > y !== y0 > y && x < ((x0 - x1) * (y - y1)) / (y0 - y1) + x1) inside = !inside
    })
    return inside
  })
}

describe.each([
  ['1:110m', coarse],
  ['1:50m', fine],
])('the %s countries', (_, atlas) => {
  const countries = countryFeatures(atlas)
  const at = (point: Point) =>
    countries.filter((c) => holds(c, point)).map((c) => c.properties.name)

  it('draw Crimea in Ukraine and leave the rest of both countries as it was', () => {
    const simferopol: Point = [34.1, 45.2]
    expect(at(simferopol)).toEqual(['Ukraine'])
    expect(at([30.5, 50.3])).toEqual(['Ukraine']) // Kyiv
    expect(at([39.5, 45.3])).toEqual(['Russia']) // Krasnodar, across the strait
    expect(at([37.6, 55.7])).toEqual(['Russia']) // Moscow
    expect(at([20.9, 54.6])).toEqual(['Russia']) // Kaliningrad
  })

  it('leave no border between Crimea and the mainland', () => {
    const ukraine = countries.find((c) => c.properties.name === 'Ukraine')
    const polygons = (ukraine?.geometry.coordinates ?? []) as GeoJSON.Position[][][]
    const withCrimea = polygons.filter(([ring = []]) => ring.some(([, lat = 0]) => lat < 45))
    expect(withCrimea).toHaveLength(1)
    expect(withCrimea[0]?.[0]?.some(([, lat = 0]) => lat > 51)).toBe(true)
  })

  it('leave out Antarctica and nothing else', () => {
    expect(countries).toHaveLength(atlas.objects.countries.geometries.length - 1)
  })
})
