import { describe, expect, it } from 'vitest'
import { dataUntil, ManifestError, parseManifest, tableFiles } from './manifest'

const manifest = parseManifest({
  version: 2,
  run_id: '20261211T111706Z',
  exported_at: '2026-12-11T11:17:09+00:00',
  data_until_utc: '2026-12-04T13:15:00',
  tables: {
    map_points: {
      rows: 3,
      partition_by: 'day',
      files: [
        {
          path: 'runs/r/map_points/day=2026-12-03/data_0.parquet',
          rows: 1,
          partition: '2026-12-03',
        },
        {
          path: 'runs/r/map_points/day=2026-12-04/data_0.parquet',
          rows: 2,
          partition: '2026-12-04',
        },
      ],
    },
    countries: {
      rows: 2,
      partition_by: null,
      files: [{ path: 'runs/r/countries/data_0.parquet', rows: 2 }],
    },
  },
})

describe('parseManifest', () => {
  it('rejects the version 1 manifest and anything without a run', () => {
    expect(() => parseManifest({ run_id: 'r', rows: {}, tables: {} })).toThrow(ManifestError)
    expect(() => parseManifest({ version: 2, tables: {} })).toThrow(ManifestError)
    expect(() => parseManifest(null)).toThrow(ManifestError)
  })
})

describe('dataUntil', () => {
  it('reads the naive export time as UTC', () => {
    expect(dataUntil(manifest)).toBe(Date.UTC(2026, 11, 4, 13, 15))
  })

  it('keeps an explicit zone and handles a missing cut-off', () => {
    expect(dataUntil({ ...manifest, data_until_utc: '2026-12-04T13:15:00+01:00' })).toBe(
      Date.UTC(2026, 11, 4, 12, 15),
    )
    expect(dataUntil({ ...manifest, data_until_utc: null })).toBeNull()
  })
})

describe('tableFiles', () => {
  it('lists every file, or only the partitions that pass the test', () => {
    expect(tableFiles(manifest, 'map_points')).toHaveLength(2)
    const days = new Set(['2026-12-04'])
    expect(
      tableFiles(manifest, 'map_points', (p) => days.has(String(p))).map((f) => f.rows),
    ).toEqual([2])
  })

  it('is empty for an unknown table or before the manifest loads', () => {
    expect(tableFiles(manifest, 'nope')).toEqual([])
    expect(tableFiles(undefined, 'countries')).toEqual([])
  })
})
