import { describe, expect, it } from 'vitest'
import { initialSheet, mapCover, settle, showing, snapHeight } from './sheet'

const AVAILABLE = 700

describe('settle', () => {
  it('goes to the nearest height when let go still', () => {
    expect(settle(150, 0, AVAILABLE)).toBe('peek')
    expect(settle(330, 0, AVAILABLE)).toBe('half')
    expect(settle(600, 0, AVAILABLE)).toBe('full')
  })

  it('follows a flick to the next height', () => {
    expect(settle(150, 1, AVAILABLE)).toBe('half')
    expect(settle(360, 1, AVAILABLE)).toBe('full')
    expect(settle(700, 1, AVAILABLE)).toBe('full')
    expect(settle(340, -1, AVAILABLE)).toBe('peek')
    expect(settle(600, -1, AVAILABLE)).toBe('half')
  })
})

describe('mapCover', () => {
  it('leaves the globe where the half sheet put it when the sheet is full', () => {
    expect(mapCover('full', false, 400, AVAILABLE)).toEqual(mapCover('half', false, 400, AVAILABLE))
    expect(mapCover('peek', false, 400, AVAILABLE).bottom).toBe(snapHeight('peek', AVAILABLE))
  })

  it('covers the right side on a phone on its side', () => {
    const cover = mapCover('half', true, 800, 300)
    expect(cover.right).toBeGreaterThan(300)
    expect(cover.bottom).toBe(0)
  })
})

describe('showing', () => {
  it('raises the sheet for a story and puts it back after', () => {
    const list = { ...initialSheet('top'), snap: 'full' as const }
    const story = showing(list, 'story')
    expect(story.snap).toBe('half')
    expect(showing(story, 'top')).toEqual(list)
  })

  it('rests each list at its own height', () => {
    expect(initialSheet('top').snap).toBe('peek')
    expect(showing(initialSheet('top'), 'ask').snap).toBe('full')
    // A story opened from the chat, then the global stories: not the chat's height.
    expect(showing(showing(initialSheet('ask'), 'story'), 'global').snap).toBe('half')
  })
})
