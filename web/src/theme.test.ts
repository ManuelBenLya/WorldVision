import { describe, expect, it } from 'vitest'
import { storyGroup, storyTypeLabel } from './theme'

describe('story colour and type', () => {
  it('colours a story only when its events confirm the type', () => {
    expect(storyGroup({ map_colour: 'conflict' })).toBe('conflict')
    expect(storyGroup({ map_colour: null })).toBe('other')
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
