import { useCallback, useMemo, useRef, useState } from 'react'
import { AskPanel } from '../ask/AskPanel'
import { citedStories, useAsk } from '../ask/useAsk'
import { headlinesToRead } from '../ask/wait'
import { BottomSheet } from '../components/BottomSheet'
import { Footer } from '../components/Footer'
import { Icon } from '../components/Icon'
import { Kpi, Kpis } from '../components/Kpi'
import { LoadError, Notice } from '../components/Notice'
import { TableScroll } from '../components/TableScroll'
import { useTheme } from '../components/ThemeProvider'
import { useCompact, useSideways } from '../components/useCompact'
import { usePanel } from '../components/usePanel'
import { useFiles, useManifest } from '../data/hooks'
import { dataUntil, tableFiles } from '../data/manifest'
import { storyShard } from '../data/shard'
import type { Country, MapPoint, StoryDetails, StoryEvent, StoryHeadline } from '../data/types'
import { hasPoint } from '../data/types'
import { decodeEntities, fmtDecimal, fmtInt, fmtPercent, fmtShortDateTime } from '../format'
import { scrollBelowHeader } from '../scroll'
import { DisplayControls, FilterBar, WindowPicker } from '../map/FilterBar'
import {
  activeFilters,
  colouringOf,
  daysInWindow,
  DEFAULT_FILTERS,
  effectiveTypes,
  filterStories,
  importanceRank,
  WINDOWS,
  windowMs,
} from '../map/filters'
import { FoldingLegend } from '../map/FoldingLegend'
import { FiltersDialog } from '../map/FiltersDialog'
import { initialSheet, mapCover, showing } from '../map/sheet'
import type { SheetView, Snap } from '../map/sheet'
import { StoryMap } from '../map/StoryMap'
import { GlobalStories, StoryPanel, Swatch, TopStories } from '../map/StoryPanel'
import { TOP_TEN, TopTen } from '../map/TopTen'
import { useMapLayers } from '../map/useMapLayers'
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
import { MapSkeleton } from './skeletons'

const TABLE_LIMIT = 300

export default function MapPage() {
  const { mode } = useTheme()
  const compact = useCompact()
  const sideways = useSideways()
  // The side panel lists the top stories, the global ones or the news chat (buttons over
  // the map); an open story takes its place, and closing it leads back. On a phone the
  // panel is a sheet over the map.
  const { filters, selected, side, filtersOpen, update, select, open, close } =
    useMapLayers(compact)
  const asking = side === 'ask'
  const chat = useAsk(asking)
  const activeTurn = chat.turns[chat.active]
  const cited = useMemo(
    () => (asking && activeTurn ? citedStories(activeTurn.stories) : []),
    [asking, activeTurn],
  )
  // The top ten under the map opens a story in the side panel: scroll up to it.
  const panel = useRef<HTMLElement>(null)

  const view: SheetView = selected ? 'story' : (side ?? 'top')
  const [sheet, setSheet] = useState(() => initialSheet(view))
  if (sheet.view !== view) setSheet(showing(sheet, view))
  const panelKey = selected ?? view
  const { box: panelBox, onScroll: onPanelScroll } = usePanel(panelKey)
  const setSnap = (snap: Snap) => {
    setSheet((current) => ({ ...current, snap }))
  }
  const cover = useCallback(
    (width: number, height: number) => mapCover(sheet.snap, sideways, width, height),
    [sheet.snap, sideways],
  )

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
  if (error) {
    return (
      <>
        <h1>World events map</h1>
        <LoadError error={error} />
      </>
    )
  }
  if (!manifest.data || !points.data) return <MapSkeleton />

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
  const activeCount = activeFilters(filters)
  const typeNames = new Map(typeOptions.map((o) => [o.value, o.label]))
  const colourOptions = typeOptions.filter((o) => hasMark(o.value))
  // Colours actually on screen: past three, some pairs look alike.
  const legend = legendGroups(colouring).filter((g) => groupCounts.get(g))
  const colouredCount = legend.filter((g) => g !== 'other').length
  const windowLabel = WINDOWS.find((w) => w.key === filters.window)?.label ?? ''
  const story = selected ? details.data?.find((s) => s.story_id === selected) : undefined
  const rank = story ? importanceRank(story.story_id, story.importance, matching) : null

  const filterBar = {
    filters,
    update,
    typeOptions,
    selectedTypes: [...types],
    colourOptions,
    selectedColoured: [...colouring.coloured].filter(hasMark),
    countryOptions,
  }

  const kpis = (
    <Kpis inline={!compact}>
      <Kpi
        label="Stories on the map"
        value={fmtInt(shown.length)}
        note={`of ${fmtInt(matching.length)}`}
      />
      <Kpi
        label="Countries"
        value={fmtInt(new Set(shown.map((p) => p.country_iso3).filter(Boolean)).size)}
      />
      <Kpi label="Outlets" value={fmtInt(new Set(shown.map((p) => p.source_name)).size)} />
      <Kpi label="Conflict stories" value={fmtPercent(conflictShare)} />
    </Kpis>
  )
  const noMatch = shown.length === 0 && (
    <Notice>No story matches the filters. Widen the time window or the news types.</Notice>
  )
  const mapCaption = (
    <p className="caption">
      {filters.view === 'density'
        ? 'Importance-weighted density. Draw as “Stories” to open them.'
        : 'Size = importance. Stories in the same city are spread in a spiral: positions are approximate (GDELT geolocates to the city centre).'}{' '}
      Window: {windowLabel.toLowerCase()} up to {fmtShortDateTime(anchor ?? 0)}.
    </p>
  )
  const answered = chat.pending === null && chat.turns.length > 0
  const closeStory = {
    label: asking ? `Back to the ${answered ? 'answer' : 'chat'}` : 'Close',
    onClose: () => {
      close('story')
    },
  }

  // What the panel shows, in the page or in the phone's sheet.
  const panelContent = selected ? (
    <StoryPanel
      story={story}
      rank={rank}
      headlines={(headlines.data ?? []).filter((h) => h.story_id === selected)}
      events={(events.data ?? []).filter((e) => e.story_id === selected)}
      loading={details.isLoading || events.isLoading || headlines.isLoading}
      blurImages={filters.blurImages}
      mode={mode}
      colouring={colouring}
      closeLabel={closeStory.label}
      onClose={closeStory.onClose}
    />
  ) : asking ? (
    <AskPanel
      chat={chat}
      headlines={headlinesToRead(shown, TOP_TEN)}
      onOpen={select}
      onCite={(turn, story) => {
        chat.setActive(turn)
        select(story.story_id)
      }}
      onClose={() => {
        close('ask')
      }}
    />
  ) : listingGlobal ? (
    <GlobalStories
      stories={globalStories}
      mode={mode}
      colouring={colouring}
      onSelect={select}
      onClose={() => {
        close('global')
      }}
    />
  ) : compact ? (
    <>
      <TopTen
        shown={shown}
        selected={null}
        mode={mode}
        colouring={colouring}
        inSheet
        onSelect={select}
      />
      {noMatch}
      {mapCaption}
      {kpis}
      <StoryTable shown={shown} selected={null} onSelect={select} />
      <Footer />
    </>
  ) : (
    <TopStories shown={shown} mode={mode} colouring={colouring} onSelect={select} />
  )

  const topTitle = shown.length
    ? `Top ${fmtInt(Math.min(TOP_TEN, shown.length))} stories`
    : 'No stories'
  const sheetTitle = selected
    ? 'Story'
    : asking
      ? 'Ask the news'
      : listingGlobal
        ? 'Global stories'
        : topTitle

  return (
    <div className="map-page">
      <div className="page-head">
        <h1>World events map</h1>
        {!compact && kpis}
      </div>
      {!compact && <FilterBar {...filterBar} />}
      <p className="visually-hidden" role="status">
        {fmtInt(shown.length)} {shown.length === 1 ? 'story' : 'stories'} on the map
      </p>
      <div className="map-layout">
        <div className="map-column">
          <div className="map-frame">
            {compact && (
              <div className="map-bar">
                <WindowPicker filters={filters} update={update} short />
                <button
                  type="button"
                  className="map-global-button"
                  aria-haspopup="dialog"
                  onClick={() => {
                    open('filters')
                  }}
                >
                  Filters{activeCount > 0 && ` (${fmtInt(activeCount)})`}
                </button>
              </div>
            )}
            <div className="map-buttons">
              <button
                type="button"
                className="map-global-button"
                aria-pressed={asking}
                title="Ask a question about this week's news: an AI answers from the headlines"
                onClick={() => {
                  if (asking) close('ask')
                  else open('ask')
                }}
              >
                <Icon name="chat" />
                Ask the news
              </button>
              {globalStories.length > 0 && (
                <button
                  type="button"
                  className="map-global-button"
                  aria-pressed={listingGlobal}
                  title="Stories that happen nowhere in particular: listed, not drawn on the globe"
                  onClick={() => {
                    if (listingGlobal) close('global')
                    else open('global')
                  }}
                >
                  <Icon name="map" />
                  Global stories ({fmtInt(globalStories.length)})
                </button>
              )}
            </div>
            <StoryMap
              shown={placed}
              matching={matching}
              view={filters.view}
              colouring={colouring}
              selected={selected}
              onSelect={(storyId) => {
                select(storyId)
                // The open story again, with the sheet lowered to see the globe.
                if (storyId === selected) setSnap('half')
              }}
              cited={cited}
              cover={compact ? cover : undefined}
            />
            {filters.view === 'stories' && legend.length > 0 && (
              <FoldingLegend>
                {legend.map((group) => (
                  <li key={group}>
                    <Swatch color={groupColor(group, MAP_MODE)} hollow={isHollow(group)} />
                    {mapGroupLabel(group, colouring, typeNames)} ({fmtInt(groupCounts.get(group))})
                  </li>
                ))}
                {colouring.by === 'topics' && colouredCount > MAX_DISTINCT_COLOURS && (
                  <li className="legend-note">
                    With more than {MAX_DISTINCT_COLOURS} colours some look alike: open a dot to
                    read its type.
                  </li>
                )}
              </FoldingLegend>
            )}
          </div>
          {!compact && (
            <div className="map-tools" role="group" aria-label="How the map is drawn">
              <DisplayControls {...filterBar} />
            </div>
          )}
          {!compact && mapCaption}
          {!compact && noMatch}
        </div>
        {compact ? (
          <BottomSheet
            title={sheetTitle}
            contentKey={panelKey}
            snap={sheet.snap}
            onSnap={setSnap}
            close={
              selected
                ? closeStory
                : side
                  ? {
                      label: 'Close',
                      onClose: () => {
                        close(side)
                      },
                    }
                  : undefined
            }
          >
            {panelContent}
          </BottomSheet>
        ) : (
          <aside
            className="panel-column"
            ref={panel}
            aria-label="Stories"
            onKeyDown={(event) => {
              if (event.key === 'Escape' && selected) closeStory.onClose()
            }}
          >
            <div className="panel-scroll" ref={panelBox} tabIndex={0} onScroll={onPanelScroll}>
              {panelContent}
            </div>
          </aside>
        )}
      </div>
      {!compact && (
        <>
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
              panelBox.current?.focus({ preventScroll: true })
            }}
          />
          <StoryTable shown={shown} selected={selected} onSelect={select} />
        </>
      )}
      {compact && filtersOpen && (
        <FiltersDialog
          {...filterBar}
          count={shown.length}
          onReset={
            activeCount > 0
              ? () => {
                  update({ ...DEFAULT_FILTERS, window: filters.window })
                }
              : undefined
          }
          onClose={() => {
            close('filters')
          }}
        />
      )}
    </div>
  )
}

function StoryTable({
  shown,
  selected,
  onSelect,
}: {
  shown: MapPoint[]
  selected: string | null
  onSelect: (storyId: string) => void
}) {
  return (
    <details className="table-section">
      <summary>Table of the {fmtInt(shown.length)} stories on the map</summary>
      <TableScroll label="Stories on the map">
        <thead>
          <tr>
            <th scope="col">Headline</th>
            <th scope="col">Type</th>
            <th scope="col">Topic</th>
            <th scope="col">Location</th>
            <th scope="col">Outlet</th>
            <th scope="col" className="num">
              Outlets
            </th>
            <th scope="col" className="num">
              Importance
            </th>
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
                    onSelect(p.story_id)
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
      </TableScroll>
      {shown.length > TABLE_LIMIT && (
        <p className="caption">The {fmtInt(TABLE_LIMIT)} most important are listed.</p>
      )}
    </details>
  )
}
