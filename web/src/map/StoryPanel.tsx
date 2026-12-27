import { useState } from 'react'
import { Icon } from '../components/Icon'
import { Bone } from '../components/Skeleton'
import { TableScroll } from '../components/TableScroll'
import type { MapPoint, StoryDetails, StoryEvent, StoryHeadline } from '../data/types'
import {
  decodeEntities,
  fmtDecimal,
  fmtInt,
  fmtShortDateTime,
  fmtSigned,
  relatedHeadlines,
  safeUrl,
  splitNames,
  titleCase,
  toneLabel,
} from '../format'
import type { Colouring, Mode } from '../theme'
import { groupColor, isHollow, storyGroup, storyTypeLabel } from '../theme'
import { StorySkeleton } from './StorySkeleton'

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
  rank,
  headlines,
  events,
  loading,
  blurImages,
  mode,
  colouring,
  closeLabel = 'Close',
  onClose,
}: {
  story: StoryDetails | undefined
  /** The story's place by importance among those matching the filters, if it is one. */
  rank: { position: number; of: number } | null
  /** The other headlines of a point that stands for several stories (ADR-0012). */
  headlines: StoryHeadline[]
  events: StoryEvent[]
  loading: boolean
  blurImages: boolean
  mode: Mode
  colouring: Colouring
  /** "Back to the answer" when the story was opened from the news chat. */
  closeLabel?: string
  onClose: () => void
}) {
  if (!story) {
    return (
      <section className="story-panel" aria-label="Story details">
        <div className="panel-top">
          <p className={loading ? 'visually-hidden' : 'caption'} role="status">
            {loading ? 'Loading the story…' : 'This story is no longer on the map.'}
          </p>
          {loading && <Bone className="bone-chip" width="8rem" />}
          <button type="button" className="button button-close" onClick={onClose}>
            <Icon name="close" />
            {closeLabel}
          </button>
        </div>
        {loading && <StorySkeleton />}
      </section>
    )
  }
  const group = storyGroup(story, colouring)
  const color = groupColor(group, mode)
  const url = safeUrl(story.source_url)
  const image = safeUrl(story.image_url)
  const others = story.n_outlets - 1
  const actors = [story.actor1_name, story.actor2_name].filter(Boolean).join(' → ')
  const tone = toneLabel(story.tone)
  const persons = splitNames(story.persons_raw)
  const organizations = splitNames(story.organizations_raw)
  return (
    <section className="story-panel" aria-label="Story details">
      <div className="panel-top">
        <span className="type-chip">
          <Swatch color={color} hollow={isHollow(group)} />
          {storyTypeLabel(story)}
        </span>
        <button type="button" className="button button-close" onClick={onClose}>
          <Icon name="close" />
          {closeLabel}
        </button>
      </div>
      <h2 className="story-title">{decodeEntities(story.title)}</h2>
      <p className="story-meta">
        <strong>{story.source_name}</strong>
        {others > 0 && ` and ${fmtInt(others)} more outlets`}
        {story.topic_name && ` · ${story.topic_name}`}
      </p>
      {image && <StoryImage key={image} src={image} blurred={blurImages} />}
      {url && (
        <a className="button primary story-read" href={url} target="_blank" rel="noreferrer">
          Read the story at the source
          <Icon name="external" />
          <span className="visually-hidden">(opens in a new tab)</span>
        </a>
      )}
      <dl className="story-metrics">
        <div>
          <dt>Importance</dt>
          <dd>
            {fmtDecimal(story.importance)}
            {rank && (
              <small>
                #{fmtInt(rank.position)} of {fmtInt(rank.of)}
              </small>
            )}
          </dd>
        </div>
        <div>
          <dt>Outlets</dt>
          <dd>{fmtInt(story.n_outlets)}</dd>
        </div>
        <div>
          <dt>Tone</dt>
          <dd>
            {fmtSigned(story.tone)}
            {tone && <small>{tone}</small>}
          </dd>
        </div>
      </dl>
      <details className="story-help">
        <summary>What these numbers mean</summary>
        <p>
          <strong>Importance</strong> is how widely the story was covered: the number of different
          headlines that tell it (copies of one headline across outlets count once), with GDELT's
          counts breaking ties, plus a bonus for countries with less news so that one country does
          not fill the map. On a log scale. The rank is among the stories that match the filters.
        </p>
        <p>
          <strong>Outlets</strong> are those that published the story, across all its headlines.
        </p>
        <p>
          <strong>Tone</strong> is GDELT's reading of the article's wording: the share of positive
          words minus the share of negative ones, in percent. Most stories fall between -8 and +5.
          It describes the language, not how serious the event is.
        </p>
      </details>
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
            : `${story.location_name ?? '—'} · precision: ${PRECISION[story.geo_precision ?? ''] ?? '—'}${
                story.geo_source === 'headline' ? ', named in the headline' : ''
              }`}
        </dd>
        <dt>First seen</dt>
        <dd>{fmtShortDateTime(story.first_seen)}</dd>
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
      {headlines.length > 0 && <RelatedHeadlines headlines={headlines} />}
      <details className="story-events">
        <summary>Extracted CAMEO events ({fmtInt(events.length)})</summary>
        <TableScroll label="Extracted CAMEO events">
          <thead>
            <tr>
              <th scope="col">Event</th>
              <th scope="col">Actor 1</th>
              <th scope="col">Actor 2</th>
              <th scope="col">Location</th>
              <th scope="col" className="num">
                Sources
              </th>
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
        </TableScroll>
      </details>
    </section>
  )
}

/**
 * The outlet's own picture, or nothing when it does not load: many outlets refuse to
 * serve theirs to other pages. A blurred one is shown by a button, not on hover: a finger
 * and a keyboard have none.
 */
function StoryImage({ src, blurred }: { src: string; blurred: boolean }) {
  const [failed, setFailed] = useState(false)
  const [revealed, setRevealed] = useState(false)
  if (failed) return null
  const hidden = blurred && !revealed
  return (
    <figure className={hidden ? 'story-image blurred' : 'story-image'}>
      <div className="story-image-frame">
        <img
          src={src}
          alt=""
          referrerPolicy="no-referrer"
          loading="lazy"
          onError={() => {
            setFailed(true)
          }}
        />
        {blurred && (
          <button
            type="button"
            className="button"
            onClick={() => {
              setRevealed(hidden)
            }}
          >
            {hidden ? 'Show the image' : 'Blur the image'}
          </button>
        )}
      </div>
      <figcaption>Image loaded from the original outlet.</figcaption>
    </figure>
  )
}

/** The headlines of the other outlets' stories about the same event, most covered first. */
function RelatedHeadlines({ headlines }: { headlines: StoryHeadline[] }) {
  const sorted = [...headlines].sort(
    (a, b) => b.n_outlets - a.n_outlets || a.first_seen - b.first_seen,
  )
  return (
    <details className="story-related" open>
      <summary>Related headlines ({fmtInt(headlines.length)})</summary>
      <p className="caption">
        Other outlets' headlines about the same event, grouped by what they say. The map draws them
        as this one point.
      </p>
      <ul>
        {sorted.map((h) => {
          const link = safeUrl(h.source_url)
          const more = h.n_outlets - 1
          return (
            <li key={h.source_url}>
              {link ? (
                <a href={link} target="_blank" rel="noreferrer">
                  {decodeEntities(h.title)}
                </a>
              ) : (
                decodeEntities(h.title)
              )}
              <span className="story-related-source">
                {h.source_name}
                {more > 0 && ` and ${fmtInt(more)} more`}
              </span>
            </li>
          )
        })}
      </ul>
    </details>
  )
}

/** Story titles as buttons (keyboard friendly), each with its mark on the map and, since a
 *  colour alone does not say it, its type in words. */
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
        const place = story.geo_source === 'global' ? null : story.location_name
        return (
          <li key={story.story_id}>
            <button
              type="button"
              onClick={() => {
                onSelect(story.story_id)
              }}
            >
              <Swatch color={groupColor(group, mode)} hollow={isHollow(group)} />
              <span className="story-line">
                <span className="story-line-title">{decodeEntities(story.title)}</span>
                <small>
                  {[storyTypeLabel(story), place, relatedHeadlines(story.n_stories)]
                    .filter(Boolean)
                    .join(' · ')}
                </small>
              </span>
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
    <section className="story-panel" aria-label="Most covered now">
      <h2 className="panel-heading">Most covered now</h2>
      <p className="caption">Open a story here, or click a point on the globe.</p>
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
