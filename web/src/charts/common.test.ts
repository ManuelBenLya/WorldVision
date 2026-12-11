import { describe, expect, it } from 'vitest'
import { COUNTRY_SHAPES, tickFormatFor } from './common'

describe('tickFormatFor', () => {
  it('formats every tick of an axis the same way', () => {
    const large = tickFormatFor(15_000)
    expect([0, 5_000, 10_000, 15_000].map(large)).toEqual(['0', '5K', '10K', '15K'])
    const small = tickFormatFor(4_100)
    expect([0, 2_000, 4_000].map(small)).toEqual(['0', '2,000', '4,000'])
  })
})

describe('COUNTRY_SHAPES', () => {
  it('keys countries by zero-padded ISO numeric code and leaves out Antarctica', () => {
    const ids = new Set(COUNTRY_SHAPES.map((f) => f.id))
    expect(ids.has('004')).toBe(true) // Afghanistan
    expect(ids.has('250')).toBe(true) // France
    expect(ids.has('010')).toBe(false)
  })
})
