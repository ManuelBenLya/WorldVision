import { describe, expect, it } from 'vitest'
import { DEGREES_PER_SECOND, MAX_SPIN_ZOOM, spinStep } from './spin'

describe('spinStep', () => {
  it('turns at full speed from afar and slows down to a stop as the camera nears', () => {
    expect(spinStep(0.8)).toBe(DEGREES_PER_SECOND)
    expect(spinStep(1.5)).toBe(DEGREES_PER_SECOND)
    expect(spinStep(2.25)).toBeCloseTo(DEGREES_PER_SECOND / 2)
    expect(spinStep(MAX_SPIN_ZOOM)).toBe(0)
    expect(spinStep(8)).toBe(0)
  })
})
