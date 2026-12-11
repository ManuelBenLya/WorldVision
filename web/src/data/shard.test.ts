import { describe, expect, it } from 'vitest'
import { storyShard } from './shard'

describe('storyShard', () => {
  it('matches the shard the dbt macro gave real stories', () => {
    // Pairs read back from a DuckDB export (transform/macros/serving.sql::story_shard).
    const exported: [string, number][] = [
      ['00006b6330883548', 0],
      ['0f00040b418acc7d', 3],
      ['130088e77378df18', 7],
      ['3a01b3fa43cb6428', 14],
      ['7c00a61e956cd6e6', 28],
      ['80021ff6e6a458d7', 32],
      ['9b0003c066d1e8f2', 39],
      ['a501ca524916cb13', 41],
      ['c200007d3996d23f', 50],
      ['d4005d8a8dbffd4b', 52],
      ['ef012a47b4d96684', 59],
      ['ff01273a62ff5742', 63],
    ]
    for (const [id, shard] of exported) expect(storyShard(id)).toBe(shard)
  })

  it('rejects anything that is not a story id', () => {
    expect(() => storyShard('../../_manifest')).toThrow()
    expect(() => storyShard('ABCDEF0123456789')).toThrow()
    expect(() => storyShard('')).toThrow()
  })
})
