const DAY = 86_400_000

/** How far apart a history's points are: a score a day, or one a month. */
export type Step = 'day' | 'month'

/** The month `n` months after (or before) the one that starts at `ms`, in UTC. */
export function addMonths(ms: number, n: number): number {
  const date = new Date(ms)
  return Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + n, 1)
}

export function addSteps(ms: number, n: number, step: Step): number {
  return step === 'day' ? ms + n * DAY : addMonths(ms, n)
}

/** The days, or the months, from `start` to `end`, both included. */
export function countSteps(start: number, end: number, step: Step): number {
  if (step === 'day') return Math.round((end - start) / DAY) + 1
  const [a, b] = [new Date(start), new Date(end)]
  return (b.getUTCFullYear() - a.getUTCFullYear()) * 12 + b.getUTCMonth() - a.getUTCMonth() + 1
}
