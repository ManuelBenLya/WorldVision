import { describe, expect, it } from 'vitest'
import {
  coverageLabel,
  decodeEntities,
  fmtDateTime,
  fmtDay,
  fmtInt,
  fmtPercent,
  fmtShortDateTime,
  fmtSigned,
  relatedHeadlines,
  safeUrl,
  splitNames,
  titleCase,
  toneLabel,
} from './format'

describe('number formats', () => {
  it('show a dash for missing values', () => {
    expect(fmtInt(null)).toBe('—')
    expect(fmtInt(Number.NaN)).toBe('—')
    expect(fmtSigned(undefined)).toBe('—')
  })

  it('format counts, signs and shares', () => {
    expect(fmtInt(2892812)).toBe('2,892,812')
    expect(fmtSigned(2.25)).toBe('+2.3')
    expect(fmtSigned(-1)).toBe('-1.0')
    expect(fmtPercent(0.236)).toBe('24%')
  })
})

describe('relatedHeadlines', () => {
  it('counts the other headlines of a point that stands for several stories', () => {
    expect(relatedHeadlines(1)).toBeNull()
    expect(relatedHeadlines(2)).toBe('+1 related headline')
    expect(relatedHeadlines(1205)).toBe('+1,204 related headlines')
  })
})

describe('coverageLabel', () => {
  it('counts headlines and outlets, singular for one', () => {
    expect(coverageLabel(1, 1)).toBe('1 headline · 1 outlet')
    expect(coverageLabel(131, 1205)).toBe('131 headlines · 1,205 outlets')
  })
})

describe('toneLabel', () => {
  it("names the wording of GDELT's tone", () => {
    expect(toneLabel(-7.1)).toBe('very negative wording')
    expect(toneLabel(-2)).toBe('negative wording')
    expect(toneLabel(-0.9)).toBe('neutral wording')
    expect(toneLabel(2.1)).toBe('positive wording')
    expect(toneLabel(5.4)).toBe('very positive wording')
    expect(toneLabel(null)).toBeNull()
  })
})

describe('clock times', () => {
  const ms = Date.UTC(2026, 11, 4, 23, 15)

  it('are shown in the reader’s zone, which can be on another day', () => {
    expect(fmtShortDateTime(ms, 'America/New_York')).toBe('04 Dec, 18:15')
    expect(fmtShortDateTime(ms, 'Europe/Madrid')).toBe('05 Dec, 00:15')
  })

  it('name the zone in the long form', () => {
    expect(fmtDateTime(ms, 'Europe/Madrid')).toBe('05 Dec 2026, 00:15 CET')
  })

  it('leave the days in UTC', () => {
    expect(fmtDay(ms)).toBe('04 Dec')
  })
})

describe('names', () => {
  it('deduplicates GDELT name lists in order and title-cases them', () => {
    expect(splitNames('xavi davies;eoin o’meara;xavi davies; ;jean-luc picard')).toEqual([
      'Xavi Davies',
      'Eoin O’meara',
      'Jean-Luc Picard',
    ])
    expect(splitNames('a;b;c', 2)).toEqual(['A', 'B'])
    expect(splitNames(null)).toEqual([])
  })

  it('capitalises accented letters', () => {
    expect(titleCase('ÉMILE ZOLA')).toBe('Émile Zola')
  })
})

describe('safeUrl', () => {
  it('lets only http(s) links through', () => {
    expect(safeUrl('https://example.com/a?b=1')).toBe('https://example.com/a?b=1')
    expect(safeUrl('javascript:alert(1)')).toBeUndefined()
    expect(safeUrl('data:text/html,<script>')).toBeUndefined()
    expect(safeUrl('not a url')).toBeUndefined()
    expect(safeUrl(null)).toBeUndefined()
  })
})

describe('decodeEntities', () => {
  it('decodes named and numeric entities as text', () => {
    expect(decodeEntities('Q&amp;A: it&#39;s &quot;over&quot; &#x2014; &lt;b&gt;')).toBe(
      'Q&A: it\'s "over" — <b>',
    )
  })

  it('leaves unknown or invalid entities alone', () => {
    expect(decodeEntities('&bogus; &#0; &#x110000; AT&T')).toBe('&bogus; &#0; &#x110000; AT&T')
  })
})
