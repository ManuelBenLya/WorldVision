import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { readParquet } from './parquet'

function fixture(name: string): ArrayBuffer {
  const bytes = readFileSync(new URL(`./fixtures/${name}.parquet`, import.meta.url))
  return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)
}

// Written by pyarrow with ZSTD: DuckDB writes INT64 timestamps, Athena UNLOAD writes INT96.
describe.each(['duckdb', 'athena'])('readParquet on %s files', (flavour) => {
  it('returns plain numbers: epoch ms for times and dates, no BigInt', async () => {
    const rows = await readParquet<Record<string, unknown>>(fixture(flavour))
    expect(rows).toEqual([
      {
        story_id: '00006b6330883548',
        n_outlets: 3,
        tone: -2.5,
        last_seen: Date.UTC(2026, 11, 4, 13, 15),
        event_day: Date.UTC(2026, 11, 4),
      },
      {
        story_id: 'ff01273a62ff5742',
        n_outlets: 2 ** 40,
        tone: null,
        last_seen: Date.UTC(2026, 11, 8, 6, 30, 0, 123),
        event_day: Date.UTC(1969, 11, 31),
      },
    ])
  })
})
