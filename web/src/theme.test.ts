import { describe, expect, it } from 'vitest'
import {
  DEFAULT_COLOURED,
  groupColor,
  GROUPS,
  hasMark,
  isHollow,
  legendGroups,
  MAP_MODE,
  MAX_DISTINCT_COLOURS,
  NEWS_TYPE_ORDER,
  storyGroup,
  storyTypeLabel,
} from './theme'

describe('story colour and type', () => {
  const events = { by: 'events' as const, coloured: new Set<string>() }
  const topics = (...types: string[]) => ({ by: 'topics' as const, coloured: new Set(types) })

  it('colours events only when they confirm the story type', () => {
    expect(storyGroup({ news_type: 'conflict', map_colour: 'conflict' }, events)).toBe('conflict')
    expect(storyGroup({ news_type: 'conflict', map_colour: null }, events)).toBe('other')
    expect(storyGroup({ news_type: 'politics', map_colour: null }, events)).toBe('other')
  })

  it('colours the topics the reader picks and greys the rest', () => {
    const picked = topics('politics', 'sport')
    expect(storyGroup({ news_type: 'politics', map_colour: null }, picked)).toBe('politics')
    expect(storyGroup({ news_type: 'sport', map_colour: null }, picked)).toBe('sport')
    expect(storyGroup({ news_type: 'conflict', map_colour: 'conflict' }, picked)).toBe('other')
    expect(storyGroup({ news_type: 'politics', map_colour: null }, topics())).toBe('other')
    // Other news stays grey even when selected, and unknown keys never get a mark.
    expect(storyGroup({ news_type: 'other', map_colour: null }, topics('other'))).toBe('other')
    expect(storyGroup({ news_type: 'toString', map_colour: null }, topics('toString'))).toBe(
      'other',
    )
  })

  it('gives every type its own mark: a hue, filled or as a ring', () => {
    const coloured = NEWS_TYPE_ORDER.filter(hasMark)
    expect(coloured).toHaveLength(13)
    const marks = coloured.map((t) => `${groupColor(t, MAP_MODE)}/${String(isHollow(t))}`)
    expect(new Set(marks).size).toBe(marks.length)
    // The events types keep the colours of the events view.
    for (const group of ['conflict', 'protest', 'cooperation'] as const) {
      expect(groupColor(group, MAP_MODE)).toBe(GROUPS[group][MAP_MODE])
    }
  })

  it('colours three filled types by default', () => {
    expect(DEFAULT_COLOURED).toHaveLength(MAX_DISTINCT_COLOURS)
    expect(DEFAULT_COLOURED.some(isHollow)).toBe(false)
  })

  it('lists the legend in the seed order, grey last', () => {
    expect(legendGroups(topics('culture', 'politics'))).toEqual(['politics', 'culture', 'other'])
    expect(legendGroups(events)).toEqual(['conflict', 'protest', 'cooperation', 'other'])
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
