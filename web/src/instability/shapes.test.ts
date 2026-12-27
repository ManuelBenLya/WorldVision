import { describe, expect, it } from 'vitest'
import { labelPoint, NAMES, SHAPES, unwrap } from './shapes'

describe('country shapes', () => {
  it('go on past the 180° meridian instead of jumping across the map', () => {
    const ring = [
      [178, 65],
      [180, 66],
      [-170, 66],
      [-172, 64],
      [178, 65],
    ]
    expect(unwrap(ring).map(([lon]) => lon)).toEqual([178, 180, 190, 188, 178])
    for (const { geometry } of SHAPES.features) {
      const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates
      for (const line of polygons.flat()) {
        for (let i = 1; i < line.length; i += 1) {
          expect(Math.abs((line[i]?.[0] ?? 0) - (line[i - 1]?.[0] ?? 0))).toBeLessThan(180)
        }
      }
    }
  })

  it('are named at the centre of their largest piece', () => {
    const square = (x: number, side: number) => [
      [
        [x, 0],
        [x + side, 0],
        [x + side, side],
        [x, side],
        [x, 0],
      ],
    ]
    expect(
      labelPoint({ type: 'MultiPolygon', coordinates: [square(0, 1), square(20, 4)] })?.at,
    ).toEqual([22, 2])
    const at = (name: string) =>
      NAMES.features.find((f) => f.properties.name === name)?.geometry.coordinates
    // Metropolitan France, not French Guiana; the contiguous United States, not Alaska.
    expect(at('France')?.[1]).toBeCloseTo(46.6, 0)
    expect(at('United States of America')?.[1]).toBeLessThan(45)
  })
})
