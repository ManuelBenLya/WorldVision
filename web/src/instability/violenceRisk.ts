import type { CountryViolenceRisk } from '../data/types'
import { fmtMonth } from '../format'

/** The month `n` months after (or before) the one that starts at `ms`, in UTC. */
export function addMonths(ms: number, n: number): number {
  const date = new Date(ms)
  return Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + n, 1)
}

/** The two months a score is about: "Dec 2026 or Jan 2027". */
export function riskMonths(monthStart: number): string {
  return `${fmtMonth(monthStart)} or ${fmtMonth(addMonths(monthStart, 1))}`
}

/** The published months whose deaths the score counts: "Aug 2026 – Oct 2026" for 3. */
export function deathMonths(monthStart: number, months: number): string {
  // The score of a month sees the deaths up to two months before.
  return `${fmtMonth(addMonths(monthStart, -1 - months))} – ${fmtMonth(addMonths(monthStart, -2))}`
}

/** A probability as a percentage that never claims certainty. */
/** Below this a probability reads "<1%", and the ranking leaves the country out. */
export const MIN_SHOWN = 0.01

export function fmtProbability(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—'
  if (value < MIN_SHOWN) return '<1%'
  if (value > 0.99) return '>99%'
  return `${Math.round(value * 100)}%`
}

/** The newest month's scores, highest first. */
export function latestRisk(rows: CountryViolenceRisk[]): CountryViolenceRisk[] {
  const latest = rows.reduce((max, r) => Math.max(max, r.month_start), -Infinity)
  return rows
    .filter((r) => r.month_start === latest)
    .sort((a, b) => b.violence_risk - a.violence_risk)
}
