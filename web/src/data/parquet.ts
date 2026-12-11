import { decompress } from 'fzstd'
import { parquetReadObjects } from 'hyparquet'
import type { Compressors, ParquetParsers } from 'hyparquet'
import { SERVING_BASE } from './manifest'

/** Both exports write ZSTD (serving/contract.py); hyparquet decodes Snappy on its own. */
const compressors: Compressors = { ZSTD: (input) => decompress(input) }

/**
 * Times become epoch milliseconds (UTC) rather than Date objects: they are compared and
 * bucketed far more often than displayed, and the exports write naive UTC timestamps.
 */
const parsers: Partial<ParquetParsers> = {
  timestampFromMilliseconds: (value: bigint) => Number(value),
  timestampFromMicroseconds: (value: bigint) => Number(value / 1000n),
  timestampFromNanoseconds: (value: bigint) => Number(value / 1_000_000n),
  dateFromDays: (days: number) => days * 86_400_000,
}

export async function readParquet<T>(file: ArrayBuffer): Promise<T[]> {
  const rows = await parquetReadObjects({ file, compressors, parsers, rowFormat: 'object' })
  // 64-bit integers (counts, ids) arrive as BigInt; every value here fits in a double.
  for (const row of rows) {
    for (const key of Object.keys(row)) {
      const value: unknown = row[key]
      if (typeof value === 'bigint') row[key] = Number(value)
    }
  }
  return rows as T[]
}

export async function fetchParquet<T>(path: string, signal?: AbortSignal): Promise<T[]> {
  const response = await fetch(`${SERVING_BASE}/${path}`, { signal })
  if (!response.ok) throw new Error(`${path}: ${response.status}`)
  return readParquet<T>(await response.arrayBuffer())
}
