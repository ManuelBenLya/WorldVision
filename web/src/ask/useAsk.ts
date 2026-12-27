import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { ask, AskError, fetchExamples, fetchQuota } from './api'
import type { AskStory, AskTurn, Examples, Quota } from './api'

/** A conversation has at most this many questions, an example's answer included. */
export const MAX_TURNS = 3

/** A question being answered, and when it was asked. */
export interface Asked {
  question: string
  at: number
}

export interface Chat {
  turns: AskTurn[]
  pending: Asked | null
  error: AskError | null
  /** The turn whose stories the map numbers: the last, or the one last cited from. */
  active: number
  examples: Examples | null | undefined
  examplesLoading: boolean
  quota: Quota | undefined
  /** The chat's API answered: false while it is not deployed or not reachable. */
  available: boolean | undefined
  full: boolean
  askQuestion: (question: string) => void
  openExample: (id: string) => void
  setActive: (turn: number) => void
  reset: () => void
}

interface State {
  turns: AskTurn[]
  conversation: string | null
  /** The example the conversation started from, until the first follow-up. */
  example: string | null
  active: number
}

const EMPTY: State = { turns: [], conversation: null, example: null, active: 0 }

/**
 * The chat's state for the map page. It lives in the page, not in the panel: the panel
 * gives way to a cited story's details and comes back with the conversation as it was.
 * `enabled` waits until the reader opens the chat to ask for the quota and the examples.
 */
export function useAsk(enabled: boolean): Chat {
  const client = useQueryClient()
  const [state, setState] = useState<State>(EMPTY)
  const [pending, setPending] = useState<Asked | null>(null)
  const [error, setError] = useState<AskError | null>(null)
  // A reset while a question is answered drops its answer.
  const generation = useRef(0)

  const quota = useQuery({
    queryKey: ['ask', 'quota'],
    queryFn: ({ signal }) => fetchQuota(signal),
    enabled,
    staleTime: 60_000,
    retry: false,
  })
  const examples = useQuery({
    queryKey: ['ask', 'examples'],
    queryFn: ({ signal }) => fetchExamples(signal),
    enabled,
    staleTime: 10 * 60_000,
    retry: false,
  })

  const askQuestion = (question: string) => {
    if (pending !== null) return
    const run = generation.current
    setPending({ question, at: Date.now() })
    setError(null)
    const request = state.conversation
      ? { question, conversation: state.conversation }
      : state.example
        ? { question, example: state.example }
        : { question }
    ask(request)
      .then((answered) => {
        if (run !== generation.current) return
        setState((current) => ({
          turns: [...current.turns, answered.turn],
          conversation: answered.conversation,
          example: null,
          active: current.turns.length,
        }))
        client.setQueryData<Quota>(['ask', 'quota'], (q) =>
          q ? { ...q, questions_left: answered.questions_left } : q,
        )
      })
      .catch((reason: unknown) => {
        if (run !== generation.current) return
        const failure =
          reason instanceof AskError
            ? reason
            : new AskError('The chat could not answer. Try again.', 'unavailable')
        setError(failure)
        if (failure.questionsLeft !== undefined) {
          const left = failure.questionsLeft
          client.setQueryData<Quota>(['ask', 'quota'], (q) =>
            q ? { ...q, questions_left: left } : q,
          )
        }
        if (failure.code === 'budget' || failure.code === 'month') {
          void client.invalidateQueries({ queryKey: ['ask', 'quota'] })
        }
      })
      .finally(() => {
        if (run === generation.current) setPending(null)
      })
  }

  const openExample = (id: string) => {
    const example = examples.data?.examples.find((e) => e.id === id)
    if (!example || pending !== null) return
    setError(null)
    setState({ turns: [example.turn], conversation: null, example: id, active: 0 })
  }

  const reset = () => {
    generation.current += 1
    setPending(null)
    setError(null)
    setState(EMPTY)
  }

  return {
    turns: state.turns,
    pending,
    error,
    active: state.active,
    examples: examples.data,
    examplesLoading: examples.isPending,
    quota: quota.data,
    available: quota.isSuccess ? true : quota.isError ? false : undefined,
    full: state.turns.length >= MAX_TURNS,
    askQuestion,
    openExample,
    setActive: (turn) => {
      setState((current) => ({ ...current, active: turn }))
    },
    reset,
  }
}

/** A cited story the map can number: one with a point. */
export interface Cited {
  n: number
  story_id: string
  at: [number, number]
}

export function citedStories(stories: AskStory[]): Cited[] {
  return stories.flatMap((s, i) =>
    s.lat !== null && s.lon !== null
      ? [{ n: i + 1, story_id: s.story_id, at: [s.lon, s.lat] as [number, number] }]
      : [],
  )
}
