import { describe, expect, it } from 'vitest'
import { globeDiameter, startZoom } from './globe'

describe('the globe at the start', () => {
  it('fits a phone and stops growing on a wide screen', () => {
    expect(startZoom(393)).toBeCloseTo(1.3, 1)
    expect(startZoom(900)).toBe(1.9)
    expect(startZoom(1600)).toBe(1.9)
  })

  it('has the size MapLibre draws, measured on screenshots', () => {
    // A laptop's map (910 x 514): from x 238 to 720 on the page. GlobePreview must match it.
    expect(Math.abs(globeDiameter(910, 514) - 482)).toBeLessThan(5)
  })
})
