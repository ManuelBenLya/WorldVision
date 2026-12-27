const integer = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
const oneDecimal = new Intl.NumberFormat('en-US', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
})

export function fmtInt(value: number | null | undefined): string {
  return value == null || Number.isNaN(value) ? '—' : integer.format(value)
}

/** "131 headlines · 205 outlets": how widely a map point was covered. */
export function coverageLabel(nStories: number, nOutlets: number): string {
  const plural = (n: number, word: string) => `${fmtInt(n)} ${word}${n === 1 ? '' : 's'}`
  return `${plural(nStories, 'headline')} · ${plural(nOutlets, 'outlet')}`
}

/** "+2 related headlines" for a map point that stands for 3 stories (ADR-0012); null for one. */
export function relatedHeadlines(nStories: number): string | null {
  const others = nStories - 1
  return others > 0 ? `+${fmtInt(others)} related headline${others === 1 ? '' : 's'}` : null
}

export function fmtDecimal(value: number | null | undefined): string {
  return value == null || Number.isNaN(value) ? '—' : oneDecimal.format(value)
}

export function fmtSigned(value: number | null | undefined, digits = 1): string {
  if (value == null || Number.isNaN(value)) return '—'
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}`
}

/**
 * A word for GDELT's tone of an article: the share of positive words minus the share of
 * negative ones, in percent. Most stories fall between -8 and +5. It describes the wording,
 * not how serious the event is.
 */
export function toneLabel(tone: number | null | undefined): string | null {
  if (tone == null || Number.isNaN(tone)) return null
  if (tone <= -5) return 'very negative wording'
  if (tone <= -1.5) return 'negative wording'
  if (tone < 1.5) return 'neutral wording'
  if (tone < 5) return 'positive wording'
  return 'very positive wording'
}

export function fmtPercent(value: number | null | undefined): string {
  return value == null || Number.isNaN(value) ? '—' : `${Math.round(value * 100)}%`
}

// Clock times are the reader's; days and months are UTC, which is how the data counts them.
const day = new Intl.DateTimeFormat('en-GB', { day: '2-digit', month: 'short', timeZone: 'UTC' })

/** "04 Dec 2026, 14:15 CET", in the reader's time zone unless another is given. */
export function fmtDateTime(ms: number, timeZone?: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZoneName: 'short',
    timeZone,
  }).format(ms)
}

/** "04 Dec, 14:15", in the reader's time zone unless another is given. */
export function fmtShortDateTime(ms: number, timeZone?: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    timeZone,
  }).format(ms)
}

/** "04 Dec" */
export function fmtDay(ms: number): string {
  return day.format(ms)
}

const month = new Intl.DateTimeFormat('en-GB', {
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
})

/** "Dec 2026" */
export function fmtMonth(ms: number): string {
  return month.format(ms)
}

/** "a;b;a;c" → ["A", "B", "C"]: deduplicated in order, title case, at most `limit`. */
export function splitNames(raw: string | null, limit = 6): string[] {
  if (!raw) return []
  const seen = new Set<string>()
  for (const name of raw.split(';')) {
    const trimmed = name.trim()
    if (trimmed) seen.add(titleCase(trimmed))
  }
  return [...seen].slice(0, limit)
}

export function titleCase(text: string): string {
  return text
    .toLowerCase()
    .replace(
      /(^|[\s\-'(/])(\p{L})/gu,
      (_, sep: string, letter: string) => sep + letter.toUpperCase(),
    )
}

/** Only http(s) links reach the page: headlines and URLs come from third-party sites. */
export function safeUrl(url: string | null | undefined): string | undefined {
  if (!url) return undefined
  try {
    const parsed = new URL(url)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.href : undefined
  } catch {
    return undefined
  }
}

const NAMED_ENTITIES: Record<string, string> = {
  amp: '&',
  lt: '<',
  gt: '>',
  quot: '"',
  apos: "'",
  nbsp: '\u00a0',
}

/** GDELT headlines sometimes keep HTML entities (&amp;, &#39;): decode them as text. */
export function decodeEntities(text: string): string {
  if (!text.includes('&')) return text
  return text.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (match, entity: string) => {
    if (entity.startsWith('#')) {
      const hex = entity[1] === 'x' || entity[1] === 'X'
      const code = Number.parseInt(entity.slice(hex ? 2 : 1), hex ? 16 : 10)
      return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : match
    }
    return NAMED_ENTITIES[entity.toLowerCase()] ?? match
  })
}
