import { afterEach, describe, expect, it, vi } from 'vitest'
import { ask, AskError, fetchExamples, fetchQuota, sha256Hex, visitorId } from './api'
import { citedStories } from './useAsk'
import type { AskStory } from './api'

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('sha256Hex', () => {
  it('hashes the UTF-8 bytes, as CloudFront checks a signed POST', async () => {
    expect(await sha256Hex('')).toBe(
      'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    )
    expect(await sha256Hex('¿España?')).toHaveLength(64)
  })
})

describe('ask', () => {
  it('posts the question with the hash of its body', async () => {
    const fetchMock = vi.fn(() =>
      Promise.resolve(
        json(200, {
          conversation: 'c',
          questions_left: 2,
          turn: {},
          model: 'm',
          data_until_utc: null,
        }),
      ),
    )
    vi.stubGlobal('fetch', fetchMock)
    const answered = await ask({ question: '¿Qué pasa en España?' })
    expect(answered.questions_left).toBe(2)
    const [path, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(path).toBe('/api/ask')
    const headers = init.headers as Record<string, string>
    expect(headers['x-amz-content-sha256']).toBe(await sha256Hex(init.body as string))
    expect(headers['x-visitor-id']).toBe(visitorId())
  })

  it('passes on the function’s refusal, with the questions left', async () => {
    vi.stubGlobal('fetch', () =>
      Promise.resolve(
        json(429, { error: 'visitor', message: 'Come back tomorrow.', questions_left: 0 }),
      ),
    )
    const error = await ask({ question: 'q' }).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(AskError)
    expect(error).toMatchObject({
      code: 'visitor',
      questionsLeft: 0,
      message: 'Come back tomorrow.',
    })
  })

  it('reads a page that is not the function as a chat that is not there', async () => {
    // An app deployed without the chat: CloudFront refuses the POST, or serves index.html.
    vi.stubGlobal('fetch', () =>
      Promise.resolve(
        new Response('<html>', { status: 403, headers: { 'content-type': 'text/html' } }),
      ),
    )
    await expect(fetchQuota()).rejects.toMatchObject({ code: 'unavailable' })
    vi.stubGlobal('fetch', () => Promise.resolve(new Response('<Error/>', { status: 504 })))
    await expect(ask({ question: 'q' })).rejects.toMatchObject({ code: 'timeout' })
    vi.stubGlobal('fetch', () => Promise.reject(new TypeError('Failed to fetch')))
    await expect(ask({ question: 'q' })).rejects.toMatchObject({ code: 'network' })
  })

  it('has no examples before the first are written', async () => {
    vi.stubGlobal('fetch', () => Promise.resolve(new Response('', { status: 404 })))
    expect(await fetchExamples()).toBeNull()
  })
})

describe('visitorId', () => {
  it('draws 32 hex digits once and keeps them', () => {
    const store = new Map<string, string>()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => store.set(key, value),
    })
    const id = visitorId()
    expect(id).toMatch(/^[0-9a-f]{32}$/)
    expect(visitorId()).toBe(id)
    store.set('worldvision-visitor', 'not an id')
    expect(visitorId()).not.toBe('not an id')
  })

  it('lasts as long as the page where storage is off', () => {
    vi.stubGlobal('localStorage', {
      getItem: () => {
        throw new DOMException('denied', 'SecurityError')
      },
    })
    expect(visitorId()).toBe(visitorId())
  })
})

describe('citedStories', () => {
  it('numbers the stories as the answer does and skips those with no point', () => {
    const story = (story_id: string, lat: number | null, lon: number | null) =>
      ({ story_id, lat, lon }) as AskStory
    expect(citedStories([story('a', 40, -3), story('b', null, null), story('c', 1, 2)])).toEqual([
      { n: 1, story_id: 'a', at: [-3, 40] },
      { n: 3, story_id: 'c', at: [2, 1] },
    ])
  })
})
