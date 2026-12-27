import { describe, expect, it } from 'vitest'
import { headlinesToRead, waitStep } from './wait'

describe('the wait for an answer', () => {
  it('goes through the steps and says when an answer is late', () => {
    const steps = [0, 3, 6, 15, 26, 27, 59].map(waitStep)
    expect(steps[0]).toMatch(/Understanding/)
    expect(steps[1]).toMatch(/Searching/)
    expect(steps.slice(2, 5).every((s) => s.startsWith('Writing'))).toBe(true)
    expect(steps[5]).toMatch(/longer than usual/)
    expect(steps[6]).toBe(steps[5])
  })

  it('offers headlines the list did not have, or the list again when it is all there is', () => {
    const shown = Array.from({ length: 40 }, (_, i) => i)
    expect(headlinesToRead(shown, 10)).toEqual(shown.slice(10, 22))
    expect(headlinesToRead(shown.slice(0, 4), 10)).toEqual([0, 1, 2, 3])
    expect(headlinesToRead([], 10)).toEqual([])
  })
})
