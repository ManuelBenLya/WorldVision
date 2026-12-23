import { useQueries, useQuery } from '@tanstack/react-query'
import type { UseQueryResult } from '@tanstack/react-query'
import { useState } from 'react'
import { fetchManifest } from './manifest'
import type { Manifest, ManifestFile } from './manifest'
import { fetchParquet } from './parquet'

/** How often a page looks for a new run (the pipeline publishes one an hour). */
export const MANIFEST_POLL_MS = 60_000

export function useManifest(): UseQueryResult<Manifest> {
  return useQuery({
    queryKey: ['manifest'],
    queryFn: ({ signal }) => fetchManifest(signal),
    refetchInterval: MANIFEST_POLL_MS,
    staleTime: MANIFEST_POLL_MS / 2,
    retry: (count, error) => count < 2 && !error.message.includes('no data'),
  })
}

export interface Rows<T> {
  /** The rows of every requested file; the previous run's while a new run loads. */
  data: T[] | undefined
  isLoading: boolean
  error: Error | null
}

interface Combined<T> {
  data: T[] | undefined
  pending: boolean
  error: Error | null
}

function combine<T>(results: UseQueryResult<T[]>[]): Combined<T> {
  const error = results.find((result) => result.error)?.error ?? null
  const pending = results.some((result) => result.isPending)
  const data = pending || error ? undefined : results.flatMap((result) => result.data ?? [])
  return { data, pending, error }
}

/**
 * Rows of a set of serving files, fetched in parallel and cached by path. Paths change
 * with every run, so a new run is a new set of queries: until it has loaded, the hook
 * keeps returning the previous rows of the same `selection`, and the page does not flash
 * empty.
 */
export function useFiles<T>(files: ManifestFile[], selection = ''): Rows<T> {
  const result = useQueries({
    queries: files.map((file) => ({
      queryKey: ['parquet', file.path],
      queryFn: ({ signal }: { signal: AbortSignal }) => fetchParquet<T>(file.path, signal),
      staleTime: Infinity,
      gcTime: 15 * 60_000,
    })),
    combine: combine<T>,
  })
  // The last complete rows, kept across renders ("storing information from previous
  // renders"). Only rows of the same selection stand in: another story shard would be wrong,
  // and so would the "no rows" of no files, which is what a page has before the manifest.
  const [kept, setKept] = useState<{ selection: string; data: T[] } | null>(null)
  if (
    files.length > 0 &&
    result.data &&
    (kept?.data !== result.data || kept.selection !== selection)
  ) {
    setKept({ selection, data: result.data })
  }
  const fallback = kept?.selection === selection ? kept.data : undefined
  return {
    data: result.data ?? (result.error ? undefined : fallback),
    isLoading: result.pending && fallback === undefined,
    error: result.error,
  }
}
