import { useCallback } from 'react'
import { useSearchParams } from 'react-router'
import { Bone, BoneBars, BoneLine, BoneText, Skeleton } from '../components/Skeleton'
import { useCompact, useSideways } from '../components/useCompact'
import { GlobePreview } from '../map/GlobePreview'
import { initialSheet, mapCover, SNAP_CSS } from '../map/sheet'
import { StoryRowsSkeleton, StorySkeleton } from '../map/StorySkeleton'

// The pages while their code or their data loads. They use the pages' own classes, so that
// each part appears where its shape was. They are in the app's first chunk: nothing here
// may import a map or a chart.

function BoneField({ width }: { width: string }) {
  return (
    <span className="field">
      <span className="field-label">
        <Bone width="5rem" />
      </span>
      <Bone className="bone-control" width={width} />
    </span>
  )
}

function BoneKpis({ count, inline = false }: { count: number; inline?: boolean }) {
  return (
    <div className={inline ? 'kpis kpis-inline' : 'kpis'} aria-hidden="true">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="kpi sheen">
          <div className="kpi-label">
            <Bone width="6.5rem" />
          </div>
          <div className="kpi-value">
            <Bone width="4rem" />
            {!inline && i < 2 && (
              <span className="kpi-note">
                <Bone width="9rem" />
              </span>
            )}
          </div>
        </div>
      ))}
    </div>
  )
}

export function MapSkeleton() {
  const compact = useCompact()
  const sideways = useSideways()
  const [params] = useSearchParams()
  const story = params.get('story')
  const { snap } = initialSheet(story ? 'story' : 'top')
  const cover = useCallback(
    (width: number, height: number) => mapCover(snap, sideways, width, height),
    [snap, sideways],
  )
  const panel = story ? <StorySkeleton /> : <StoryRowsSkeleton rows={compact ? 3 : 5} />
  return (
    <Skeleton className="map-page" label="Loading the map…">
      <div className="page-head">
        <h1>World events map</h1>
        {!compact && <BoneKpis count={4} inline />}
      </div>
      {!compact && (
        <div className="filter-bar sheen" aria-hidden="true">
          {['24.7rem', '11rem', '11rem', '15rem'].map((width, i) => (
            <BoneField key={i} width={width} />
          ))}
        </div>
      )}
      <div className="map-layout">
        <div className="map-column">
          <div className="map-frame">
            {compact && (
              <div className="map-bar" aria-hidden="true">
                <Bone className="bone-map-button" width="100%" />
                <Bone className="bone-map-button" width="6rem" />
              </div>
            )}
            <div className="story-map" />
            <GlobePreview cover={compact ? cover : undefined} />
          </div>
          {!compact && (
            <div className="map-tools sheen" aria-hidden="true">
              {['9.2rem', '11rem', '9.7rem', '7rem'].map((width) => (
                <BoneField key={width} width={width} />
              ))}
            </div>
          )}
        </div>
        {compact ? (
          <div
            className="sheet"
            style={{ height: sideways ? '100%' : SNAP_CSS[snap] }}
            aria-hidden="true"
          >
            <div className="sheet-handle">
              <Bone width="8rem" />
            </div>
            <div className="sheet-body sheen">{panel}</div>
          </div>
        ) : (
          <aside className="panel-column" aria-hidden="true">
            <div className="panel-scroll">
              <div className="story-panel sheen">
                {!story && (
                  <>
                    <Bone className="bone-heading" width="11rem" />
                    <Bone width="88%" />
                  </>
                )}
                {panel}
              </div>
            </div>
          </aside>
        )}
      </div>
    </Skeleton>
  )
}

export function DashboardSkeleton() {
  return (
    <Skeleton>
      <h1>Dashboard</h1>
      <p className="lede">
        What the world’s news is about: the stories on the news map, by type and country, kept day
        by day.
      </p>
      <div className="filter-bar sheen" aria-hidden="true">
        {['16rem', '11rem', '11rem', '11rem'].map((width, i) => (
          <BoneField key={i} width={width} />
        ))}
      </div>
      <div className="caption">
        <BoneText lines={2} />
      </div>
      <BoneKpis count={4} />
      <div className="two-columns" aria-hidden="true">
        <section className="card sheen">
          <Bone className="bone-heading" width="9rem" />
          <BoneBars rows={13} />
        </section>
        <section className="card sheen">
          <Bone className="bone-heading" width="13rem" />
          <BoneBars rows={15} />
        </section>
      </div>
      <section className="card sheen" aria-hidden="true">
        <Bone className="bone-heading" width="11rem" />
        <Bone className="bone-block bone-world" />
      </section>
    </Skeleton>
  )
}

export function IndexSkeleton() {
  const compact = useCompact()
  return (
    <Skeleton>
      <h1>Instability index</h1>
      <div className="notice bone-notice sheen" aria-hidden="true">
        <BoneText lines={compact ? 10 : 3} />
      </div>
      <div className="caption">
        <Bone width="24rem" />
      </div>
      <div className="two-columns index-top" aria-hidden="true">
        <section className="card sheen">
          <Bone className="bone-heading" width="16rem" />
          <div className="top-controls">
            <Bone className="bone-control" width="17rem" />
            <Bone className="bone-control" width="7rem" />
          </div>
          <div className="caption">
            <BoneText lines={3} />
          </div>
          <div className="bone-rows">
            {Array.from({ length: 15 }, (_, i) => (
              <span key={i}>
                <Bone width={`${26 + ((i * 23) % 26)}%`} />
                <Bone width="2.5rem" />
              </span>
            ))}
          </div>
        </section>
        <section className="card">
          <Bone className="bone-heading" width="12rem" />
          <ScoreMapSkeleton />
          <div className="sheen">
            <Bone className="bone-heading bone-legend" width="10rem" />
            <Bone className="bone-heading" width="62%" />
            <div className="caption">
              <BoneText lines={compact ? 6 : 4} />
            </div>
          </div>
        </section>
      </div>
      <section className="card sheen" aria-hidden="true">
        <Bone className="bone-heading" width="10rem" />
        <BoneKpis count={4} />
        <div className="two-columns">
          <BoneBars rows={3} />
          <BoneLine height={150} />
        </div>
      </section>
    </Skeleton>
  )
}

/** The index page's map: the sea, until MapLibre draws the countries over it. */
export function ScoreMapSkeleton() {
  return <div className="score-map-loading sheen" />
}
