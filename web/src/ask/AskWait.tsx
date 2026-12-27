import { useEffect, useRef, useState } from 'react'
import { Bone, BoneText } from '../components/Skeleton'
import type { MapPoint } from '../data/types'
import { decodeEntities } from '../format'
import { storyTypeLabel } from '../theme'
import type { Asked } from './useAsk'
import { waitStep } from './wait'

/** Time to read a headline, its place and its outlet. */
const HEADLINE_MS = 5000

/**
 * While an answer is written: the step it is probably at, the shape it will have, and the
 * map's headlines to read meanwhile. Opening one does not lose the answer.
 */
export function AskWait({
  asked,
  headlines,
  onOpen,
}: {
  asked: Asked
  headlines: MapPoint[]
  onOpen: (storyId: string) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  // The form is under this: on a phone, sending it leaves the panel scrolled past it.
  useEffect(() => {
    box.current?.scrollIntoView({ block: 'nearest' })
  }, [])
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => {
      setNow(Date.now())
    }, 1000)
    return () => {
      clearInterval(timer)
    }
  }, [])
  // The bar's animation starts where the wait is, also after reading a story.
  const [offset] = useState(() => asked.at - Date.now())
  const seconds = Math.max(0, Math.floor((now - asked.at) / 1000))
  const step = waitStep(seconds)
  return (
    <div ref={box} className="ask-turn ask-wait">
      <p className="ask-question">{asked.question}</p>
      <p className="visually-hidden" role="status">
        Answering: it usually takes about 15 seconds.
      </p>
      <div aria-hidden="true">
        <p className="ask-step">
          <span key={step}>{step}</span>
          <span className="ask-seconds">{seconds} s</span>
        </p>
        <div className="ask-progress">
          <i style={{ animationDelay: `${offset}ms` }} />
        </div>
        <div className="ask-draft sheen">
          <Bone width="72%" />
          {[2, 1, 2].map((lines, i) => (
            <span key={i} className="ask-draft-point">
              <BoneText lines={lines} />
              <Bone className="ask-draft-cite" />
            </span>
          ))}
        </div>
      </div>
      {headlines.length > 0 && <Headlines stories={headlines} onOpen={onOpen} />}
    </div>
  )
}

/** One headline at a time. It waits while the pointer or the focus is on it. */
function Headlines({
  stories,
  onOpen,
}: {
  stories: MapPoint[]
  onOpen: (storyId: string) => void
}) {
  const [index, setIndex] = useState(0)
  const [held, setHeld] = useState(false)
  useEffect(() => {
    if (held) return
    const timer = setInterval(() => {
      setIndex((i) => i + 1)
    }, HEADLINE_MS)
    return () => {
      clearInterval(timer)
    }
  }, [held])
  const story = stories[index % stories.length]
  if (!story) return null
  const hold = () => {
    setHeld(true)
  }
  const release = () => {
    setHeld(false)
  }
  return (
    <div className="ask-meanwhile">
      <p className="caption">Meanwhile, on the map:</p>
      <button
        type="button"
        onPointerEnter={(event) => {
          if (event.pointerType === 'mouse') hold()
        }}
        onPointerLeave={release}
        onFocus={hold}
        onBlur={release}
        onClick={() => {
          onOpen(story.story_id)
        }}
      >
        <span key={story.story_id} className="ask-headline">
          <strong>{decodeEntities(story.title)}</strong>
          <small>
            {[
              storyTypeLabel(story),
              story.geo_source === 'global' ? 'Global' : story.location_name,
              story.source_name,
            ]
              .filter(Boolean)
              .join(' · ')}
          </small>
        </span>
      </button>
    </div>
  )
}
