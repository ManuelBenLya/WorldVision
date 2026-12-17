import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { AskPanel } from '../ask/AskPanel'
import { citedStories, useAsk } from '../ask/useAsk'
import { Kpi } from '../components/Kpi'
import { MultiSelect } from '../components/MultiSelect'
import { DataState } from '../components/Notice'
import { useTheme } from '../components/ThemeProvider'
import { useFiles, useManifest } from '../data/hooks'
import { dataUntil, tableFiles } from '../data/manifest'
import { STORY_ID, storyShard } from '../data/shard'
import type { Country, MapPoint, StoryDetails, StoryEvent, StoryHeadline } from '../data/types'
import { hasPoint } from '../data/types'
import { decodeEntities, fmtDecimal, fmtInt, fmtPercent, fmtShortDateTime } from '../format'
import { scrollBelowHeader } from '../scroll'
import {
  colouringOf,
  daysInWindow,
  effectiveTypes,
  filterStories,
  filtersFromParams,
  filtersToParams,
  importanceRank,
  TOP_N,
  WINDOWS,
  windowMs,
} from '../map/filters'
import type { MapFilters } from '../map/filters'
import { StoryMap } from '../map/StoryMap'
import { GlobalStories, StoryPanel, Swatch, TopStories } from '../map/StoryPanel'
import { TopTen } from '../map/TopTen'
import type { MapGroup } from '../theme'
import {
  groupColor,
  hasMark,
  isHollow,
  legendGroups,
  MAP_MODE,
  MAX_DISTINCT_COLOURS,
  mapGroupLabel,
  NEWS_TYPE_ORDER,
  storyGroup,
  storyTypeLabel,
} from '../theme'

const TABLE_LIMIT = 300

/** The query string without the selected story, as a stable string. */
function withoutStory(params: URLSearchParams): string {
  const rest = new URLSearchParams(params)
  rest.delete('story')
  return rest.toString()
}

export default function MapPage() {
  const { mode } = useTheme()
  const [params, setParams] = useSearchParams()
  // The side panel lists the top stories, the global ones or the news chat (buttons over
  // the map); an open story takes its place, and closing it leads back.
  const [side, setSide] = useState<'top' | 'global' | 'ask'>('top')
  const asking = side === 'ask'
  const chat = useAsk(asking)
  const activeTurn = chat.turns[chat.active]
  const cited = useMemo(
    () => (asking && activeTurn ? citedStories(activeTurn.stories) : []),
    [asking, activeTurn],
  )
  // The top ten under the map opens a story in the side panel: scroll up to it.
  const panel = useRef<HTMLElement>(null)
  // Opening a story changes only ?story=: the filters, and the stories they select, stay put.
  const filterKey = withoutStory(params)
  const filters = useMemo(() => filtersFromParams(new URLSearchParams(filterKey)), [filterKey])
  const rawStory = params.get('story')
  const selected = rawStory && STORY_ID.test(rawStory) ? rawStory : null

  const manifest = useManifest()
  const anchor = manifest.data ? dataUntil(manifest.data) : null

  // Only the days of the window: the default 24 hours is one or two files.
  const days = anchor === null ? null : daysInWindow(anchor, windowMs(filters.window))
  const dayKey = days ? [...days].sort().join(',') : ''
  const pointFiles = useMemo(
    () => (days ? tableFiles(manifest.data, 'map_points', (d) => days.has(String(d))) : []),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [manifest.data, dayKey],
  )
  const points = useFiles<MapPoint>(pointFiles)
  const countries = useFiles<Country>(tableFiles(manifest.data, 'countries'))

  const shard = selected ? storyShard(selected) : null
  const details = useFiles<StoryDetails>(
    shard === null ? [] : tableFiles(manifest.data, 'story_details', (p) => p === shard),
    `shard-${shard}`,
  )
  const events = useFiles<StoryEvent>(
    shard === null ? [] : tableFiles(manifest.data, 'story_events', (p) => p === shard),
    `shard-${shard}`,
  )
  const headlines = useFiles<StoryHeadline>(
    shard === null ? [] : tableFiles(manifest.data, 'story_headlines', (p) => p === shard),
    `shard-${shard}`,
  )

  const update = (change: Partial<MapFilters>) => {
    setParams((current) => filtersToParams({ ...filters, ...change }, current), { replace: true })
  }
  const select = (storyId: string | null) => {
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (storyId) next.set('story', storyId)
        else next.delete('story')
        return next
      },
      { replace: true },
    )
  }

  // The news types and countries present, in one pass over the window's stories.
  const { typeOptions, countryOptions } = useMemo(() => {
    const names = new Map<string, string>()
    const present = new Set<string | null>()
    for (const p of points.data ?? []) {
      if (!names.has(p.news_type)) names.set(p.news_type, p.news_type_name)
      present.add(p.country_iso3)
    }
    const rank = (key: string) => {
      const i = NEWS_TYPE_ORDER.indexOf(key)
      return i === -1 ? NEWS_TYPE_ORDER.length : i
    }
    return {
      typeOptions: [...names]
        .sort(([a, an], [b, bn]) => rank(a) - rank(b) || an.localeCompare(bn))
        .map(([value, label]) => ({ value, label })),
      countryOptions: (countries.data ?? [])
        .filter((c) => present.has(c.country_iso3))
        .map((c) => ({ value: c.country_iso3, label: c.country_name }))
        .sort((a, b) => a.label.localeCompare(b.label)),
    }
  }, [points.data, countries.data])

  const types = useMemo(
    () =>
      effectiveTypes(
        filters,
        typeOptions.map((o) => o.value),
      ),
    [filters, typeOptions],
  )
  const colouring = useMemo(() => colouringOf(filters), [filters])
  const { matching, shown, placed } = useMemo(
    () =>
      points.data && anchor !== null
        ? filterStories(points.data, filters, types, anchor)
        : { matching: [], shown: [], placed: [] },
    [points.data, filters, types, anchor],
  )

  const error = manifest.error ?? points.error
  if (error || !manifest.data || !points.data) {
    return (
      <>
        <h1>World events map</h1>
        <DataState error={error} loading={!error} />
      </>
    )
  }

  const groupCounts = new Map<MapGroup, number>()
  let conflicts = 0
  for (const p of shown) {
    const group = storyGroup(p, colouring)
    groupCounts.set(group, (groupCounts.get(group) ?? 0) + 1)
    if (p.map_colour === 'conflict') conflicts += 1
  }
  const conflictShare = shown.length ? conflicts / shown.length : 0
  // Global stories have no point: the globe cannot draw them.
  const globalStories = shown.filter((p) => !hasPoint(p))
  const listingGlobal = side === 'global' && !selected && globalStories.length > 0
  const typeNames = new Map(typeOptions.map((o) => [o.value, o.label]))
  const colourOptions = typeOptions.filter((o) => hasMark(o.value))
  // Colours actually on screen: past three, some pairs look alike.
  const legend = legendGroups(colouring).filter((g) => groupCounts.get(g))
  const colouredCount = legend.filter((g) => g !== 'other').length
  const windowLabel = WINDOWS.find((w) => w.key === filters.window)?.label ?? ''
  const story = selected ? details.data?.find((s) => s.story_id === selected) : undefined
  const rank = story ? importanceRank(story.story_id, story.importance, matching) : null

  return (
    <div className="map-page">
      <h1>World events map</h1>
      <FilterBar
        filters={filters}
        update={update}
        typeOptions={typeOptions}
        selectedTypes={[...types]}
        colourOptions={colourOptions}
        selectedColoured={[...colouring.coloured].filter(hasMark)}
        countryOptions={countryOptions}
      />
      <div className="kpis">
        <Kpi
          label="Stories on the map"
          value={fmtInt(shown.length)}
          note={`of ${fmtInt(matching.length)} filtered`}
        />
        <Kpi
          label="Countries"
          value={fmtInt(new Set(shown.map((p) => p.country_iso3).filter(Boolean)).size)}
        />
        <Kpi
          label="Distinct outlets"
          value={fmtInt(new Set(shown.map((p) => p.source_name)).size)}
        />
        <Kpi label="Conflict stories" value={fmtPercent(conflictShare)} />
      </div>
      <div className="map-layout">
        <div className="map-column">
          <div className="map-frame">
            <div className="map-buttons">
              <button
                type="button"
                className="map-global-button"
                aria-pressed={asking}
                title="Ask a question about this week's news: an AI answers from the headlines"
                onClick={() => {
                  if (selected) select(null)
                  setSide(asking ? 'top' : 'ask')
                }}
              >
                💬 Ask the news
              </button>
              {globalStories.length > 0 && (
                <button
                  type="button"
                  className="map-global-button"
                  aria-pressed={listingGlobal}
                  title="Stories that happen nowhere in particular: listed, not drawn on the globe"
                  onClick={() => {
                    if (selected) select(null)
                    setSide(listingGlobal ? 'top' : 'global')
                  }}
                >
                  🌐 Global stories ({fmtInt(globalStories.length)})
                </button>
              )}
            </div>
            <StoryMap
              shown={placed}
              matching={matching}
              view={filters.view}
              colouring={colouring}
              selected={selected}
              onSelect={select}
              cited={cited}
            />
            {filters.view === 'stories' && (
              <ul className="legend map-legend" aria-label="Legend">
                {legend.map((group) => (
                  <li key={group}>
                    <Swatch color={groupColor(group, MAP_MODE)} hollow={isHollow(group)} />
                    {mapGroupLabel(group, colouring, typeNames)} ({fmtInt(groupCounts.get(group))})
                  </li>
                ))}
                {colouring.by === 'topics' && colouredCount > MAX_DISTINCT_COLOURS && (
                  <li className="legend-note">
                    With more than {MAX_DISTINCT_COLOURS} colours some look alike: hover a dot to
                    read its type.
                  </li>
                )}
              </ul>
            )}
          </div>
          <p className="caption">
            {filters.view === 'density'
              ? 'Importance-weighted density. Switch to “Stories” to click.'
              : 'Size = importance. Stories in the same city are spread in a spiral: positions are approximate (GDELT geolocates to the city centre).'}{' '}
            Window: {windowLabel.toLowerCase()} up to {fmtShortDateTime(anchor ?? 0)} UTC.
          </p>
          {shown.length === 0 && (
            <p className="notice notice-info">
              No story matches the filters. Widen the time window or the news types.
            </p>
          )}
        </div>
        <aside className="panel-column" ref={panel}>
          {selected ? (
            <StoryPanel
              story={story}
              rank={rank}
              headlines={(headlines.data ?? []).filter((h) => h.story_id === selected)}
              events={(events.data ?? []).filter((e) => e.story_id === selected)}
              loading={details.isLoading || events.isLoading || headlines.isLoading}
              blurImages={filters.blurImages}
              mode={mode}
              colouring={colouring}
              closeLabel={asking ? 'Back to the answer' : 'Close'}
              onClose={() => {
                select(null)
              }}
            />
          ) : asking ? (
            <AskPanel
              chat={chat}
              onCite={(turn, story) => {
                chat.setActive(turn)
                select(story.story_id)
              }}
              onClose={() => {
                setSide('top')
              }}
            />
          ) : listingGlobal ? (
            <GlobalStories
              stories={globalStories}
              mode={mode}
              colouring={colouring}
              onSelect={select}
              onClose={() => {
                setSide('top')
              }}
            />
          ) : (
            <TopStories shown={shown} mode={mode} colouring={colouring} onSelect={select} />
          )}
        </aside>
      </div>
      <TopTen
        shown={shown}
        selected={selected}
        mode={mode}
        colouring={colouring}
        onSelect={(storyId) => {
          select(storyId)
          // The side panel starts level with the map on a wide screen and below it on a
          // narrow one.
          scrollBelowHeader(panel.current)
        }}
      />
      <details className="table-section">
        <summary>Table of the {fmtInt(shown.length)} stories on the map</summary>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Headline</th>
                <th>Type</th>
                <th>Topic</th>
                <th>Location</th>
                <th>Outlet</th>
                <th className="num">Outlets</th>
                <th className="num">Importance</th>
              </tr>
            </thead>
            <tbody>
              {shown.slice(0, TABLE_LIMIT).map((p) => (
                <tr key={p.story_id} aria-selected={p.story_id === selected}>
                  <td>
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => {
                        select(p.story_id)
                      }}
                    >
                      {decodeEntities(p.title)}
                    </button>
                  </td>
                  <td>{storyTypeLabel(p)}</td>
                  <td>{p.topic_name}</td>
                  <td>{p.geo_source === 'global' ? 'Global' : p.location_name}</td>
                  <td>{p.source_name}</td>
                  <td className="num">{fmtInt(p.n_outlets)}</td>
                  <td className="num">{fmtDecimal(p.importance)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {shown.length > TABLE_LIMIT && (
          <p className="caption">The {fmtInt(TABLE_LIMIT)} most important are listed.</p>
        )}
      </details>
    </div>
  )
}

function FilterBar({
  filters,
  update,
  typeOptions,
  selectedTypes,
  colourOptions,
  selectedColoured,
  countryOptions,
}: {
  filters: MapFilters
  update: (change: Partial<MapFilters>) => void
  typeOptions: { value: string; label: string }[]
  selectedTypes: string[]
  colourOptions: { value: string; label: string }[]
  selectedColoured: string[]
  countryOptions: { value: string; label: string }[]
}) {
  // Typing updates the URL a moment after the last key, not on every key.
  const [query, setQuery] = useState(filters.query)
  useEffect(() => {
    if (query === filters.query) return
    const timer = setTimeout(() => {
      update({ query })
    }, 300)
    return () => {
      clearTimeout(timer)
    }
  })
  return (
    <form
      className="filter-bar"
      aria-label="Map filters"
      onSubmit={(e) => {
        e.preventDefault()
      }}
    >
      <fieldset className="segmented" aria-label="Time window">
        {WINDOWS.map((w) => (
          <button
            key={w.key}
            type="button"
            aria-pressed={filters.window === w.key}
            onClick={() => {
              update({ window: w.key })
            }}
          >
            {w.label}
          </button>
        ))}
      </fieldset>
      <MultiSelect
        label="News types"
        options={typeOptions}
        selected={selectedTypes}
        onChange={(types) => {
          update({ types })
        }}
        placeholder="None"
      />
      <MultiSelect
        label="Countries"
        options={countryOptions}
        selected={filters.countries}
        onChange={(countries) => {
          update({ countries })
        }}
      />
      <label className="field">
        <span className="field-label">Search headlines</span>
        <input
          type="search"
          placeholder="e.g. ceasefire, election…"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value)
          }}
        />
      </label>
      <label className="field">
        <span className="field-label">Maximum stories</span>
        <select
          value={filters.topN}
          onChange={(e) => {
            update({ topN: Number(e.target.value) })
          }}
        >
          {[250, 500, TOP_N.default, 1000, 2000, 3000, TOP_N.max].map((n) => (
            <option key={n} value={n}>
              {fmtInt(n)}
            </option>
          ))}
        </select>
      </label>
      <fieldset className="segmented" aria-label="Colour by">
        {(['topics', 'events'] as const).map((colourBy) => (
          <button
            key={colourBy}
            type="button"
            aria-pressed={filters.colourBy === colourBy}
            title={
              colourBy === 'topics'
                ? 'Colour politics, economy and culture'
                : 'Colour conflict, protests and cooperation confirmed by their events'
            }
            onClick={() => {
              update({ colourBy })
            }}
          >
            {colourBy === 'topics' ? 'Topics' : 'Events'}
          </button>
        ))}
      </fieldset>
      {filters.colourBy === 'topics' && (
        <MultiSelect
          label="Coloured types"
          options={colourOptions}
          selected={selectedColoured}
          onChange={(coloured) => {
            update({ coloured })
          }}
          placeholder="None"
        />
      )}
      <fieldset className="segmented" aria-label="View">
        {(['stories', 'density'] as const).map((view) => (
          <button
            key={view}
            type="button"
            aria-pressed={filters.view === view}
            onClick={() => {
              update({ view })
            }}
          >
            {view === 'stories' ? 'Stories' : 'Density'}
          </button>
        ))}
      </fieldset>
      <label
        className="toggle"
        title="23% of events only name the country: they would all be drawn at its centre."
      >
        <input
          type="checkbox"
          checked={filters.includeCountryLevel}
          onChange={(e) => {
            update({ includeCountryLevel: e.target.checked })
          }}
        />
        Country-level stories
      </label>
      <label className="toggle" title="Useful with violent content.">
        <input
          type="checkbox"
          checked={filters.blurImages}
          onChange={(e) => {
            update({ blurImages: e.target.checked })
          }}
        />
        Blur images
      </label>
    </form>
  )
}
