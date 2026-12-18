/**
 * The news chat's API (ADR-0014), on the app's own origin: CloudFront sends /api/* to a
 * Lambda function URL, and the example answers are a file next to the serving manifest.
 * CloudFront signs the requests it forwards, and a signed POST must carry the SHA-256 of
 * its body: the browser computes it. Every request names the visitor by an anonymous
 * random id the browser keeps, which the daily questions are counted against.
 */

export const MAX_QUESTION_CHARS = 300

/** A story the answer cites, numbered by its place in `stories` (from 1). */
export interface AskStory {
  story_id: string
  title: string
  other_titles: string[]
  source_name: string | null
  source_url: string | null
  n_headlines: number
  news_type: string
  news_type_name: string
  country_iso3: string | null
  country_name: string | null
  location_name: string | null
  lat: number | null
  lon: number | null
  first_seen: string
  last_seen: string
}

export interface AskPoint {
  text: string
  /** The story it rests on: 1 is `stories[0]`. */
  story: number
}

export interface AskTurn {
  question: string
  intro: string
  points: AskPoint[]
  note: string
  stories: AskStory[]
}

export interface Answered {
  conversation: string
  questions_left: number
  turn: AskTurn
  model: string
  data_until_utc: string | null
}

export interface Quota {
  questions_left: number
  questions_per_day: number
  /** False once the day's or the month's budget is spent: nobody can ask until it renews. */
  budget_left: boolean
  /** Which budget is spent, when one is: the day's (until midnight UTC) or the month's. */
  budget_spent?: 'day' | 'month' | null
}

export interface Example {
  id: string
  turn: AskTurn
}

export interface Examples {
  generated_at: string
  data_until_utc: string | null
  model: string
  examples: Example[]
}

export interface AskRequest {
  question: string
  conversation?: string
  example?: string
}

/** What went wrong, in words for the reader; `code` is the API's (or `unavailable`). */
export class AskError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly questionsLeft?: number,
  ) {
    super(message)
    this.name = 'AskError'
  }
}

const UNAVAILABLE = 'The chat is not available right now.'

const VISITOR_KEY = 'worldvision-visitor'
let sessionVisitor: string | null = null

function newVisitorId(): string {
  return crypto.randomUUID().replaceAll('-', '')
}

/**
 * The visitor's anonymous id: 32 random hex digits, drawn once and kept in this browser.
 * Where storage is off it lasts as long as the page.
 */
export function visitorId(): string {
  try {
    const stored = localStorage.getItem(VISITOR_KEY)
    if (stored && /^[0-9a-f]{32}$/.test(stored)) return stored
    const drawn = newVisitorId()
    localStorage.setItem(VISITOR_KEY, drawn)
    return drawn
  } catch {
    sessionVisitor ??= newVisitorId()
    return sessionVisitor
  }
}

export async function sha256Hex(text: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('')
}

interface ErrorBody {
  error?: string
  message?: string
  questions_left?: number
}

/** The JSON of a response from the function. Anything else came from CloudFront or from
 *  the web origin (an app deployed without the chat): the chat is not there. */
async function functionJson(response: Response): Promise<unknown> {
  if (!response.headers.get('content-type')?.includes('application/json')) {
    if (response.status === 504) {
      throw new AskError(
        'The answer took too long. Try again in a minute, or ask a shorter question.',
        'timeout',
      )
    }
    throw new AskError(UNAVAILABLE, 'unavailable')
  }
  const body: unknown = await response.json()
  if (!response.ok) {
    const error = body as ErrorBody
    throw new AskError(
      error.message ?? UNAVAILABLE,
      error.error ?? 'unavailable',
      error.questions_left,
    )
  }
  return body
}

async function call(path: string, init: RequestInit): Promise<unknown> {
  let response: Response
  try {
    response = await fetch(path, init)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new AskError(
      'The chat could not be reached. Check the connection and try again.',
      'network',
    )
  }
  return functionJson(response)
}

export async function ask(request: AskRequest, signal?: AbortSignal): Promise<Answered> {
  const body = JSON.stringify(request)
  return (await call('/api/ask', {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      'x-amz-content-sha256': await sha256Hex(body),
      'x-visitor-id': visitorId(),
    },
    body,
    signal,
  })) as Answered
}

export async function fetchQuota(signal?: AbortSignal): Promise<Quota> {
  return (await call('/api/quota', { signal, headers: { 'x-visitor-id': visitorId() } })) as Quota
}

/** The day's example answers, or null before the first are written. */
export async function fetchExamples(signal?: AbortSignal): Promise<Examples | null> {
  const response = await fetch('/serving/ask/examples.json', { signal, cache: 'no-cache' })
  if (!response.ok || !response.headers.get('content-type')?.includes('json')) return null
  return (await response.json()) as Examples
}
