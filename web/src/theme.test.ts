import { describe, expect, it } from 'vitest'
import { groupColor, MAP_GROUP_ORDER, MAP_MODE, storyGroup, storyTypeLabel } from './theme'

describe('story colour and type', () => {
  it('colours events only when they confirm the story type', () => {
    expect(storyGroup({ news_type: 'conflict', map_colour: 'conflict' }, 'events')).toBe('conflict')
    expect(storyGroup({ news_type: 'conflict', map_colour: null }, 'events')).toBe('other')
    expect(storyGroup({ news_type: 'politics', map_colour: null }, 'events')).toBe('other')
  })

  it('colours the three topics and greys everything else, conflict included', () => {
    expect(storyGroup({ news_type: 'politics', map_colour: null }, 'topics')).toBe('politics')
    expect(storyGroup({ news_type: 'culture', map_colour: null }, 'topics')).toBe('culture')
    expect(storyGroup({ news_type: 'conflict', map_colour: 'conflict' }, 'topics')).toBe('other')
    expect(storyGroup({ news_type: 'sport', map_colour: null }, 'topics')).toBe('other')
    expect(storyGroup({ news_type: 'toString', map_colour: null }, 'topics')).toBe('other')
  })

  it('never shares a colour between the two views', () => {
    const colours = (['topics', 'events'] as const).flatMap((by) =>
      MAP_GROUP_ORDER[by].filter((g) => g !== 'other').map((g) => groupColor(g, MAP_MODE)),
    )
    expect(new Set(colours).size).toBe(colours.length)
  })

  it('flags a coloured type its events do not confirm, and only that', () => {
    const conflict = { news_type: 'conflict', news_type_name: 'Conflict' }
    expect(storyTypeLabel({ ...conflict, map_colour: 'conflict' })).toBe('Conflict')
    expect(storyTypeLabel({ ...conflict, map_colour: null })).toBe('Conflict (unconfirmed)')
    expect(storyTypeLabel({ news_type: 'sport', news_type_name: 'Sport', map_colour: null })).toBe(
      'Sport',
    )
  })
})
