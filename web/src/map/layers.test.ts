import { describe, expect, it } from 'vitest'
import { closed, entriesOf, layersOf, opened, sideOf } from './layers'
import type { OpenLayer } from './layers'

const ask: OpenLayer = { layer: 'ask', entries: 1 }
const story: OpenLayer = { layer: 'story', entries: 1 }

describe('layersOf', () => {
  it('ignores a state that is not ours', () => {
    expect(layersOf(null, false)).toEqual([])
    expect(layersOf('text', false)).toEqual([])
    expect(
      layersOf({ layers: [null, { layer: 'other', entries: 1 }, { layer: 'ask' }] }, false),
    ).toEqual([])
  })

  it('agrees with the URL about the story', () => {
    // A shared link: a story with no entry to go back over.
    expect(layersOf(null, true)).toEqual([{ layer: 'story', entries: 0 }])
    expect(layersOf({ layers: [ask, story] }, true)).toEqual([ask, story])
    expect(layersOf({ layers: [ask, story] }, false)).toEqual([ask])
  })
})

describe('opened', () => {
  it('pushes an entry on a phone and none on a wide screen', () => {
    expect(opened([], 'ask', true)).toEqual({ layers: [ask], push: true })
    expect(opened([], 'ask', false)).toEqual({
      layers: [{ layer: 'ask', entries: 0 }],
      push: false,
    })
  })

  it('puts a story over the list it was opened from', () => {
    const { layers, push } = opened([ask], 'story', true)
    expect(layers).toEqual([ask, story])
    expect(push).toBe(true)
    expect(sideOf(layers)).toBe('ask')
  })

  it('swaps one story for another without a new entry', () => {
    expect(opened([ask, story], 'story', true)).toEqual({ layers: [ask, story], push: false })
  })

  it('takes over the entries of the layers it replaces', () => {
    const { layers, push } = opened([ask, story], 'global', true)
    expect(push).toBe(false)
    expect(layers).toEqual([{ layer: 'global', entries: 2 }])
    expect(closed(layers, 'global')).toEqual({ layers: [], back: 2 })
  })

  it('puts the filters over anything', () => {
    expect(opened([ask, story], 'filters', true).layers).toHaveLength(3)
  })
})

describe('closed', () => {
  it('goes back over the layer and what is on it', () => {
    expect(closed([ask, story], 'story')).toEqual({ layers: [ask], back: 1 })
    expect(closed([ask, story], 'ask')).toEqual({ layers: [], back: 2 })
  })

  it('replaces the entry when the layer has none', () => {
    expect(closed([{ layer: 'story', entries: 0 }], 'story')).toEqual({ layers: [], back: 0 })
    expect(closed([ask], 'filters')).toEqual({ layers: [ask], back: 0 })
  })
})

it('counts entries', () => {
  expect(entriesOf([ask, story, { layer: 'filters', entries: 0 }])).toBe(2)
})
