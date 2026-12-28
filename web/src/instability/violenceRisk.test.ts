import { describe, expect, it } from 'vitest'
import type { CountryViolenceRisk } from '../data/types'
import { addMonths } from '../charts/steps'
import { deathMonths, fmtProbability, latestRisk, riskLines, riskMonths } from './violenceRisk'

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

  it('names the facts behind a country on the map', () => {
    const chad = {
      violence_risk: 0.673,
      deaths_3m: 85,
      deaths_12m: 1294,
      political_stability: -1.62,
    }
    expect(riskLines(chad)).toEqual([
      'Violence risk: 67%',
      'Deaths: 85 in 3 months, 1,294 in 12',
      'Political stability: -1.6',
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
