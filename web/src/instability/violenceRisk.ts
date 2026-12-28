import { addMonths } from '../charts/steps'
import type { CountryViolenceRisk } from '../data/types'
import { fmtInt, fmtMonth, fmtSigned } from '../format'

/** The two months a score is about: "Dec 2026 or Jan 2027". */
export function riskMonths(monthStart: number): string {
  return `${fmtMonth(monthStart)} or ${fmtMonth(addMonths(monthStart, 1))}`
}

/** The published months whose deaths the score counts: "Aug 2026 – Oct 2026" for 3. */
export function deathMonths(monthStart: number, months: number): string {
  // The score of a month sees the deaths up to two months before.
  return `${fmtMonth(addMonths(monthStart, -1 - months))} – ${fmtMonth(addMonths(monthStart, -2))}`
}

/** Below this a probability reads "<1%", and the ranking leaves the country out. */
export const MIN_SHOWN = 0.01

/** A probability as a percentage that never claims certainty. */
export function fmtProbability(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—'
  if (value < MIN_SHOWN) return '<1%'
  if (value > 0.99) return '>99%'
  return `${Math.round(value * 100)}%`
}

/** The score and the three facts it comes from, for the map's label. */
export function riskLines(
  r: Pick<
    CountryViolenceRisk,
    'violence_risk' | 'deaths_3m' | 'deaths_12m' | 'political_stability'
  >,
): string[] {
  return [
    `Violence risk: ${fmtProbability(r.violence_risk)}`,
    `Deaths: ${fmtInt(r.deaths_3m)} in 3 months, ${fmtInt(r.deaths_12m)} in 12`,
    `Political stability: ${fmtSigned(r.political_stability)}`,
  ]
}

/** The newest month's scores, highest first. */
export function latestRisk(rows: CountryViolenceRisk[]): CountryViolenceRisk[] {
  const latest = rows.reduce((max, r) => Math.max(max, r.month_start), -Infinity)
  return rows
    .filter((r) => r.month_start === latest)
    .sort((a, b) => b.violence_risk - a.violence_risk)
}
