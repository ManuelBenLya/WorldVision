import { describe, expect, it } from 'vitest'
import type { CountryViolenceRisk } from '../data/types'
import { addMonths } from '../charts/steps'
import { deathMonths, fmtProbability, latestRisk, riskMonths } from './violenceRisk'

const DECEMBER = Date.UTC(2026, 11, 1)

describe('violence risk', () => {
  it('names the two months a score is about, across the new year', () => {
    expect(riskMonths(DECEMBER)).toBe('Dec 2026 or Jan 2027')
    expect(addMonths(DECEMBER, 1)).toBe(Date.UTC(2027, 0, 1))
  })

  it('names the published months it counts', () => {
    expect(deathMonths(DECEMBER, 3)).toBe('Aug 2026 – Oct 2026')
    expect(deathMonths(DECEMBER, 12)).toBe('Nov 2025 – Oct 2026')
  })

  it('never claims certainty', () => {
    expect([0.0004, 0.01, 0.554, 0.99, 0.9991, null].map(fmtProbability)).toEqual([
      '<1%',
      '1%',
      '55%',
      '99%',
      '>99%',
      '—',
    ])
  })

  it('keeps the newest month, highest first', () => {
    const row = (country_iso3: string, month_start: number, violence_risk: number) =>
      ({ country_iso3, month_start, violence_risk }) as CountryViolenceRisk
    const rows = [
      row('AAA', DECEMBER, 0.2),
      row('BBB', DECEMBER, 0.9),
      row('CCC', addMonths(DECEMBER, -1), 1),
    ]
    expect(latestRisk(rows).map((r) => r.country_iso3)).toEqual(['BBB', 'AAA'])
    expect(latestRisk([])).toEqual([])
  })
})
