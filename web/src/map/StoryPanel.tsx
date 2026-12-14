import type { MapPoint, StoryDetails, StoryEvent } from '../data/types'
import {
  decodeEntities,
  fmtDecimal,
  fmtInt,
  fmtShortDateTime,
  fmtSigned,
  safeUrl,
  splitNames,
  titleCase,
} from '../format'
import type { Colouring, Mode } from '../theme'
import { groupColor, isHollow, storyGroup, storyTypeLabel } from '../theme'

const PRECISION: Record<string, string> = {
  city: 'city',
  region: 'region',
  country: 'country only',
}

/** A legend mark: a filled dot, or a ring for the types the map draws as rings. */
export function Swatch({ color, hollow = false }: { color: string; hollow?: boolean }) {
  return (
    <span
      className={hollow ? 'swatch swatch-ring' : 'swatch'}
      style={hollow ? { borderColor: color } : { background: color }}
      aria-hidden="true"
    />
  )
}

export function StoryPanel({
  story,
  events,
  loading,
  blurImages,
  mode,
  colouring,
  onClose,
}: {
  story: StoryDetails | undefined
  events: StoryEvent[]
  loading: boolean
  blurImages: boolean
  mode: Mode
  colouring: Colouring
  onClose: () => void
}) {
  if (!story) {
    return (
      <section className="story-panel" aria-live="polite">
        <p className="loading">
          {loading ? 'Loading the story…' : 'This story is no longer on the map.'}
        </p>
        <button type="button" className="button" onClick={onClose}>
          Close
        </button>
      </section>
    )
  }
  const group = storyGroup(story, colouring)
  const color = groupColor(group, mode)
  const url = safeUrl(story.source_url)
  const image = safeUrl(story.image_url)
  const others = story.n_outlets - 1
  const actors = [story.actor1_name, story.actor2_name].filter(Boolean).join(' → ')
  const persons = splitNames(story.persons_raw)
  const organizations = splitNames(story.organizations_raw)
  return (
    <section className="story-panel" aria-label="Story details">
      {image ? (
        <figure className={blurImages ? 'story-image blurred' : 'story-image'}>
          <img src={image} alt="" referrerPolicy="no-referrer" loading="lazy" />
          <figcaption>
            {blurImages ? 'Hover to see the image · ' : ''}Image loaded from the original outlet.
          </figcaption>
        </figure>
      ) : (
        <div
          className="story-image-placeholder"
          style={{ background: `${color}22` }}
          aria-hidden="true"
        >
          📰
        </div>
      )}
      <h2 className="story-title">
        {url ? (
          <a href={url} target="_blank" rel="noreferrer">
            {decodeEntities(story.title)}
          </a>
        ) : (
          decodeEntities(story.title)
        )}
      </h2>
      <p className="story-meta">
        <Swatch color={color} hollow={isHollow(group)} />
        {[storyTypeLabel(story), story.topic_name].filter(Boolean).join(' · ')} ·{' '}
        <strong>{story.source_name}</strong>
        {others > 0 && ` and ${fmtInt(others)} more outlets`}
      </p>
      <dl className="story-metrics">
        <div>
          <dt>Importance</dt>
          <dd>{fmtDecimal(story.importance)}</dd>
        </div>
        <div>
          <dt>Sources</dt>
          <dd>{fmtInt(story.num_sources)}</dd>
        </div>
        <div>
          <dt>Tone</dt>
          <dd>{fmtSigned(story.tone)}</dd>
        </div>
      </dl>
      <dl className="story-facts">
        <dt>What</dt>
        <dd>
          {story.event_description ?? story.event_code ?? '—'}
          {story.root_description && ` (${story.root_description.toLowerCase()})`}
        </dd>
        {actors && (
          <>
            <dt>Actors</dt>
            <dd>{titleCase(actors)}</dd>
          </>
        )}
        <dt>Where</dt>
        <dd>
          {story.geo_source === 'global'
            ? 'Global: it happens nowhere in particular'
            : `${story.location_name ?? '—'} · precision: ${PRECISION[story.geo_precision ?? ''] ?? '—'}`}
        </dd>
        <dt>First seen</dt>
        <dd>{fmtShortDateTime(story.first_seen)} UTC</dd>
        {persons.length > 0 && (
          <>
            <dt>People</dt>
            <dd>{persons.join(', ')}</dd>
          </>
        )}
        {organizations.length > 0 && (
          <>
            <dt>Organizations</dt>
            <dd>{organizations.join(', ')}</dd>
          </>
        )}
      </dl>
      <details className="story-events">
        <summary>Extracted CAMEO events ({fmtInt(events.length)})</summary>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Event</th>
                <th>Actor 1</th>
                <th>Actor 2</th>
                <th>Location</th>
                <th className="num">Sources</th>
              </tr>
            </thead>
            <tbody>
              {events.map((e) => (
                <tr key={e.event_id}>
                  <td>{e.event_description ?? e.event_code}</td>
                  <td>{e.actor1_name ? titleCase(e.actor1_name) : ''}</td>
                  <td>{e.actor2_name ? titleCase(e.actor2_name) : ''}</td>
                  <td>{e.location_name}</td>
                  <td className="num">{fmtInt(e.num_sources)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <div className="story-actions">
        {url && (
          <a className="button primary" href={url} target="_blank" rel="noreferrer">
            Read the story at the source ↗
          </a>
        )}
        <button type="button" className="button" onClick={onClose}>
          Close
        </button>
      </div>
    </section>
  )
}

/** Story titles as buttons (keyboard friendly), each with its mark on the map. */
function StoryButtons({
  stories,
  mode,
  colouring,
  onSelect,
}: {
  stories: MapPoint[]
  mode: Mode
  colouring: Colouring
  onSelect: (storyId: string) => void
}) {
  return (
    <ol className="top-stories">
      {stories.map((story) => {
        const group = storyGroup(story, colouring)
        return (
          <li key={story.story_id}>
            <button
              type="button"
              onClick={() => {
                onSelect(story.story_id)
              }}
            >
              <Swatch color={groupColor(group, mode)} hollow={isHollow(group)} />
              <span>{decodeEntities(story.title)}</span>
            </button>
          </li>
        )
      })}
    </ol>
  )
}

/** Shown before any story is picked: the top stories. */
export function TopStories({
  shown,
  mode,
  colouring,
  onSelect,
}: {
  shown: MapPoint[]
  mode: Mode
  colouring: Colouring
  onSelect: (storyId: string) => void
}) {
  return (
    <section className="story-panel" aria-label="Top stories">
      <h2 className="panel-heading">Click a point on the map</h2>
      <p className="caption">Or start with the top stories of the window:</p>
      <StoryButtons
        stories={shown.slice(0, 6)}
        mode={mode}
        colouring={colouring}
        onSelect={onSelect}
      />
    </section>
  )
}

const GLOBAL_LIMIT = 50

/**
 * Stories that happen nowhere in particular (`geo_source` global): the globe cannot draw
 * them, so a button over the map lists them here, most important first.
 */
export function GlobalStories({
  stories,
  mode,
  colouring,
  onSelect,
  onClose,
}: {
  stories: MapPoint[]
  mode: Mode
  colouring: Colouring
  onSelect: (storyId: string) => void
  onClose: () => void
}) {
  return (
    <section className="story-panel" aria-label="Global stories">
      <h2 className="panel-heading">Global stories</h2>
      <p className="caption">
        They happen nowhere in particular (world markets, the climate, a global study), so the globe
        does not draw them.{' '}
        {stories.length > GLOBAL_LIMIT
          ? `The ${fmtInt(GLOBAL_LIMIT)} most important of ${fmtInt(stories.length)}:`
          : 'Most important first:'}
      </p>
      <StoryButtons
        stories={stories.slice(0, GLOBAL_LIMIT)}
        mode={mode}
        colouring={colouring}
        onSelect={onSelect}
      />
      <button type="button" className="button panel-back" onClick={onClose}>
        Back to the top stories
      </button>
    </section>
  )
}
