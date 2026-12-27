import { useState } from 'react'
import { Notice } from '../components/Notice'
import { BoneText } from '../components/Skeleton'
import type { MapPoint } from '../data/types'
import { decodeEntities, fmtDay } from '../format'
import { MAX_QUESTION_CHARS } from './api'
import type { AskStory, AskTurn } from './api'
import { AskWait } from './AskWait'
import type { Chat } from './useAsk'

/** The model that writes the answers (ADR-0014: the only one that passed the test). */
const FALLBACK_MODEL = 'Kimi K3.1'

/**
 * "Ask the news": questions about the week's headlines, answered by an LLM that may only
 * use them and cites one story per point. A citation opens the story and flies the globe
 * to it; the story's panel leads back here.
 */
export function AskPanel({
  chat,
  headlines,
  onOpen,
  onCite,
  onClose,
}: {
  chat: Chat
  /** Stories of the map to read while an answer is written; `onOpen` opens one. */
  headlines: MapPoint[]
  onOpen: (storyId: string) => void
  /** A citation was clicked: `turn` is the turn's index, `story` its cited story. */
  onCite: (turn: number, story: AskStory) => void
  onClose: () => void
}) {
  const [question, setQuestion] = useState('')
  // The turns already here when the panel opened: the ones that arrive later come in moving.
  const [before] = useState(() => new Set(chat.turns))
  const model = chat.examples?.model ?? FALLBACK_MODEL
  const left = chat.quota?.questions_left
  const budgetSpent = chat.quota?.budget_left === false
  const canAsk =
    chat.available === true && !budgetSpent && left !== 0 && !chat.full && chat.pending === null
  const examples = chat.examples?.examples ?? []
  // Answered once a week (ADR-0014 amendment), from the stories of that day's export.
  const answeredOn = chat.examples ? Date.parse(chat.examples.generated_at) : NaN

  return (
    <section className="story-panel ask-panel" aria-label="Ask the news">
      <h2 className="panel-heading">Ask the news</h2>
      <p className="caption">
        An AI ({model}) answers from this week&apos;s headlines on the map, and from nothing else.
        It can be wrong: each point links to the story it rests on, so check them.
      </p>

      {chat.turns.length === 0 && chat.pending === null && examples.length > 0 && (
        <div className="ask-examples">
          <p className="caption">
            {Number.isNaN(answeredOn) ? 'Answered' : `Answered on ${fmtDay(answeredOn)}`}, free to
            open:
          </p>
          <ul className="top-stories">
            {examples.map((example) => (
              <li key={example.id}>
                <button
                  type="button"
                  onClick={() => {
                    chat.openExample(example.id)
                  }}
                >
                  {example.turn.question}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {chat.examplesLoading && chat.turns.length === 0 && chat.pending === null && (
        <ul className="top-stories bone-examples sheen" aria-hidden="true">
          {[1, 2, 1, 2, 1].map((lines, i) => (
            <li key={i}>
              <BoneText lines={lines} />
            </li>
          ))}
        </ul>
      )}

      <ol className="ask-turns" aria-live="polite">
        {chat.turns.map((turn, i) => (
          <TurnView
            // Turns are only ever appended: their place is their identity.
            key={i}
            turn={turn}
            active={i === chat.active && chat.turns.length > 1}
            arriving={!before.has(turn)}
            onCite={(story) => {
              onCite(i, story)
            }}
          />
        ))}
      </ol>
      {chat.pending !== null && (
        <AskWait asked={chat.pending} headlines={headlines} onOpen={onOpen} />
      )}

      {chat.error && <Notice tone="error">{chat.error.message}</Notice>}
      {chat.available === false && !chat.error && (
        <Notice tone="warning">
          The chat is not available right now{examples.length ? ': the examples still are.' : '.'}
        </Notice>
      )}
      {budgetSpent && (
        <Notice tone="warning">
          {chat.quota?.budget_spent === 'month'
            ? 'The chat has spent this month’s budget. Questions open again on the 1st (UTC); the examples stay open.'
            : 'The chat has spent today’s budget. Questions open again at midnight UTC; the examples stay open.'}
        </Notice>
      )}

      {chat.full ? (
        <p className="caption">This conversation is full: start a new one to ask more.</p>
      ) : (
        <form
          className="ask-form"
          onSubmit={(event) => {
            event.preventDefault()
            const text = question.trim()
            if (!text || !canAsk) return
            chat.askQuestion(text)
            setQuestion('')
          }}
        >
          <label className="field">
            <span className="field-label">
              {chat.turns.length ? 'Ask a follow-up' : 'Your question, in any language'}
            </span>
            <textarea
              rows={2}
              maxLength={MAX_QUESTION_CHARS}
              value={question}
              placeholder="e.g. What happened in Spain this week?"
              disabled={!canAsk}
              onChange={(event) => {
                setQuestion(event.target.value)
              }}
              onKeyDown={(event) => {
                // Enter asks, Shift+Enter starts a new line.
                if (event.key === 'Enter' && !event.shiftKey) {
                  event.preventDefault()
                  event.currentTarget.form?.requestSubmit()
                }
              }}
            />
          </label>
          <div className="ask-form-foot">
            <span className="caption">
              {left === undefined
                ? `${question.length}/${MAX_QUESTION_CHARS}`
                : `${left} of ${chat.quota?.questions_per_day ?? 3} questions left today · ${question.length}/${MAX_QUESTION_CHARS}`}
            </span>
            <button type="submit" className="button primary" disabled={!canAsk || !question.trim()}>
              Ask
            </button>
          </div>
        </form>
      )}

      <div className="story-actions">
        {chat.turns.length > 0 && (
          <button type="button" className="button" onClick={chat.reset}>
            New conversation
          </button>
        )}
        <button type="button" className="button" onClick={onClose}>
          Back to the top stories
        </button>
      </div>
    </section>
  )
}

function TurnView({
  turn,
  active,
  arriving,
  onCite,
}: {
  turn: AskTurn
  active: boolean
  arriving: boolean
  onCite: (story: AskStory) => void
}) {
  const cite = (n: number) => {
    const story = turn.stories[n - 1]
    if (story) onCite(story)
  }
  return (
    <li
      className={`ask-turn ${active ? 'ask-turn-active' : ''} ${arriving ? 'ask-turn-arriving' : ''}`}
    >
      <p className="ask-question">{turn.question}</p>
      {turn.intro && <p className="ask-intro">{turn.intro}</p>}
      {turn.points.length > 0 && (
        <ul className="ask-points">
          {turn.points.map((point, i) => (
            // The first points come one after another, the rest together.
            <li key={i} style={{ animationDelay: `${Math.min(i + 1, 8) * 90}ms` }}>
              {point.text}{' '}
              <button
                type="button"
                className="cite"
                title={decodeEntities(turn.stories[point.story - 1]?.title ?? '')}
                aria-label={`Story ${point.story}: show it on the map`}
                onClick={() => {
                  cite(point.story)
                }}
              >
                {point.story}
              </button>
            </li>
          ))}
        </ul>
      )}
      {turn.note && <p className="ask-note">{turn.note}</p>}
      {turn.stories.length > 0 && (
        <details className="ask-sources">
          <summary>Sources ({turn.stories.length})</summary>
          <ol>
            {turn.stories.map((story, i) => (
              <li key={story.story_id}>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => {
                    cite(i + 1)
                  }}
                >
                  {decodeEntities(story.title)}
                </button>
                <span className="caption">
                  {' '}
                  · {[story.source_name, story.country_name].filter(Boolean).join(' · ')}
                </span>
              </li>
            ))}
          </ol>
        </details>
      )}
    </li>
  )
}
