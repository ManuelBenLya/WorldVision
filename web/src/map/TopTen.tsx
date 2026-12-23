import type { MapPoint } from '../data/types'
import { coverageLabel, decodeEntities, fmtInt } from '../format'
import type { Colouring, Mode } from '../theme'
import { groupColor, isHollow, storyGroup, storyTypeLabel } from '../theme'
import { Swatch } from './StoryPanel'

export const TOP_TEN = 10

/**
 * The ten most important stories that match the filters, under the map. `shown` is
 * sorted by importance (filterStories does), so the list follows every filter: window,
 * types, countries, search and the maximum number of stories.
 */
export function TopTen({
  shown,
  selected,
  mode,
  colouring,
  inSheet = false,
  onSelect,
}: {
  shown: MapPoint[]
  selected: string | null
  mode: Mode
  colouring: Colouring
  /** In the phone's sheet, which has the title: the list comes first, its note after. */
  inSheet?: boolean
  onSelect: (storyId: string) => void
}) {
  const stories = shown.slice(0, TOP_TEN)
  if (stories.length === 0) return null
  const note = (
    <p className="caption">
      The most important stories that match the filters{inSheet ? '' : ' above'}: those told by the
      most different headlines, with a bonus for countries with less news.{' '}
      {inSheet ? 'Tap' : 'Click'} one to open it on the map.
    </p>
  )
  return (
    <section
      className="top-ten"
      aria-labelledby={inSheet ? undefined : 'top-ten-heading'}
      aria-label={inSheet ? 'Top stories' : undefined}
    >
      {!inSheet && (
        <>
          <h2 id="top-ten-heading">Top {fmtInt(stories.length)} stories</h2>
          {note}
        </>
      )}
      <ol className="top-ten-list">
        {stories.map((story, i) => {
          const group = storyGroup(story, colouring)
          const place = story.geo_source === 'global' ? 'Global' : story.location_name
          return (
            <li key={story.story_id}>
              <button
                type="button"
                aria-current={story.story_id === selected ? 'true' : undefined}
                onClick={() => {
                  onSelect(story.story_id)
                }}
              >
                <span className="top-ten-rank" aria-hidden="true">
                  {i + 1}
                </span>
                <span className="top-ten-body">
                  <span className="top-ten-title">
                    <Swatch color={groupColor(group, mode)} hollow={isHollow(group)} />
                    {decodeEntities(story.title)}
                  </span>
                  <span className="top-ten-meta">
                    {[storyTypeLabel(story), place, coverageLabel(story.n_stories, story.n_outlets)]
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                </span>
              </button>
            </li>
          )
        })}
      </ol>
      {inSheet && note}
    </section>
  )
}
