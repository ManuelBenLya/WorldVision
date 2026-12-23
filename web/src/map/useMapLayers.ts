import { useEffect, useMemo, useRef } from 'react'
import {
  NavigationType,
  useLocation,
  useNavigate,
  useNavigationType,
  useSearchParams,
} from 'react-router'
import { STORY_ID } from '../data/shard'
import { filtersFromParams, filtersToParams } from './filters'
import type { MapFilters } from './filters'
import { closed, entriesOf, layersOf, opened, sideOf } from './layers'
import type { Layer, OpenLayer, Side } from './layers'

/** The query string without the selected story, as a stable string. */
function withoutStory(params: URLSearchParams): string {
  const rest = new URLSearchParams(params)
  rest.delete('story')
  return rest.toString()
}

/**
 * The map page's state in the history: the filters and the open story in the URL, and
 * what is open over the map in the entry's state (layers.ts). On a phone each layer has
 * an entry, so Back closes it; filters always replace the current entry.
 */
export function useMapLayers(compact: boolean) {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const arrival = useNavigationType()
  const { state } = useLocation() as { state: unknown }

  // Opening a story changes only ?story=: the filters, and the stories they select, stay put.
  const filterKey = withoutStory(params)
  const filters = useMemo(() => filtersFromParams(new URLSearchParams(filterKey)), [filterKey])
  const rawStory = params.get('story')
  const selected = rawStory && STORY_ID.test(rawStory) ? rawStory : null
  const layers = useMemo(() => layersOf(state, selected !== null), [state, selected])

  const go = (next: OpenLayer[], push: boolean, change: (params: URLSearchParams) => void) => {
    setParams(
      (current) => {
        const params = new URLSearchParams(current)
        change(params)
        return params
      },
      { replace: !push, state: { layers: next } },
    )
  }

  // Going back over a layer lands on an entry with the filters it was opened with: those
  // changed since then stay.
  const latest = useRef({ filters, entries: entriesOf(layers) })
  useEffect(() => {
    const before = latest.current
    const entries = entriesOf(layers)
    if (arrival === NavigationType.Pop && entries < before.entries) {
      latest.current = { filters: before.filters, entries }
      const kept = filtersToParams(before.filters, params)
      if (kept.toString() !== params.toString()) {
        setParams(kept, { replace: true, state: { layers } })
      }
      return
    }
    latest.current = { filters, entries }
  }, [arrival, filters, layers, params, setParams])

  const update = (change: Partial<MapFilters>) => {
    const next = { ...filters, ...change }
    // At once, not on the next render: a layer may close right after.
    latest.current = { ...latest.current, filters: next }
    setParams((current) => filtersToParams(next, current), { replace: true, state: { layers } })
  }

  const select = (storyId: string) => {
    const next = opened(layers, 'story', compact)
    go(next.layers, next.push, (params) => {
      params.set('story', storyId)
    })
  }

  /** Opens a list, the chat or the filters. A list takes the place of the open story. */
  const open = (layer: Side | 'filters') => {
    const next = opened(layers, layer, compact)
    go(next.layers, next.push, (params) => {
      if (layer !== 'filters') params.delete('story')
    })
  }

  const close = (layer: Layer) => {
    const next = closed(layers, layer)
    if (next.back > 0) {
      void navigate(-next.back)
      return
    }
    go(next.layers, false, (params) => {
      if (!next.layers.some((entry) => entry.layer === 'story')) params.delete('story')
    })
  }

  return {
    filters,
    selected,
    side: sideOf(layers),
    filtersOpen: layers.some((entry) => entry.layer === 'filters'),
    update,
    select,
    open,
    close,
  }
}
