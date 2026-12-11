import { SERVING_BASE } from './manifest'
import type { DecodeRequest, DecodeResponse } from './parquet.worker'

/**
 * Decoding a day of map points takes tens of milliseconds, a week far more: done on the
 * main thread it stalls the map. Files are fetched here and handed (transferred, not
 * copied) to a small pool of workers, which send back the rows. Where workers are not
 * available files are decoded in place, with the decoder loaded on demand (the worker has
 * its own copy, so the page's first chunk does not carry it). If a worker fails to load,
 * its files fail, and TanStack Query's retry fetches them again and decodes them in place.
 */
const POOL_SIZE = Math.min(2, Math.max(1, navigator.hardwareConcurrency - 1))

interface Pending {
  resolve: (rows: unknown[]) => void
  reject: (error: Error) => void
}

let pool: Worker[] | null = null
let broken = false
let next = 0
let nextId = 0
const pending = new Map<number, Pending>()

function startPool(): Worker[] | null {
  if (broken || typeof Worker === 'undefined') return null
  if (pool) return pool
  try {
    pool = Array.from({ length: POOL_SIZE }, () => {
      const worker = new Worker(new URL('./parquet.worker.ts', import.meta.url), {
        type: 'module',
        name: 'parquet',
      })
      worker.onmessage = ({ data }: MessageEvent<DecodeResponse>) => {
        const request = pending.get(data.id)
        if (!request) return // aborted meanwhile
        pending.delete(data.id)
        if ('error' in data) request.reject(new Error(data.error))
        else request.resolve(data.rows)
      }
      worker.onerror = (event) => {
        // A worker that cannot load: decode in place from now on.
        event.preventDefault()
        broken = true
        pool = null
        for (const [id, request] of pending) {
          pending.delete(id)
          request.reject(new Error(`parquet worker failed: ${event.message}`))
        }
      }
      return worker
    })
  } catch {
    broken = true
    pool = null
  }
  return pool
}

function decode<T>(file: ArrayBuffer, signal?: AbortSignal): Promise<T[]> {
  const workers = startPool()
  const worker = workers?.[next++ % workers.length]
  if (!worker) return import('./decode').then(({ readParquet }) => readParquet<T>(file))
  const id = nextId++
  return new Promise<T[]>((resolve, reject) => {
    pending.set(id, { resolve: resolve as (rows: unknown[]) => void, reject })
    signal?.addEventListener('abort', () => {
      if (pending.delete(id)) reject(new DOMException('Aborted', 'AbortError'))
    })
    const request: DecodeRequest = { id, file }
    worker.postMessage(request, [file])
  })
}

export async function fetchParquet<T>(path: string, signal?: AbortSignal): Promise<T[]> {
  const response = await fetch(`${SERVING_BASE}/${path}`, { signal })
  if (!response.ok) throw new Error(`${path}: ${response.status}`)
  return decode<T>(await response.arrayBuffer(), signal)
}
