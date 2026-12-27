import { describe, expect, it } from 'vitest'
import type { CountryTopStory } from '../data/types'
import { firstStories, unusualCountries } from './ranking'

const country = (country_iso3: string) => ({ country_iso3 })
const names = (rows: { country_iso3: string }[]) => rows.map((r) => r.country_iso3)

describe('unusual countries', () => {
  const ranked = ['TCD', 'ISL', 'FIN', 'MOZ', 'GHA'].map(country)
  const articles = [
    { country_iso3: 'TCD', date_day: 0, violence_articles_7d: 72 },
    { country_iso3: 'ISL', date_day: 0, violence_articles_7d: 30 },
    { country_iso3: 'FIN', date_day: 0, violence_articles_7d: 50 },
    { country_iso3: 'MOZ', date_day: 0, violence_articles_7d: 25 },
  ]
  const risk = new Map([
    ['ISL', { violence_risk: 0.0002 }],
    ['MOZ', { violence_risk: 0.67 }],
    ['GHA', { violence_risk: 0.06 }],
  ])

  it('need enough articles about violence, or a known risk, and keep their order', () => {
    expect(names(unusualCountries(ranked, articles, risk))).toEqual(['TCD', 'FIN', 'MOZ'])
  })

  it('are all of them when the export has no count of articles', () => {
    expect(unusualCountries(ranked, [], risk)).toEqual(ranked)
  })
})

it('takes the first story of each country, whatever the order of the file', () => {
  const story = (country_iso3: string, story_rank: number) =>
    ({ country_iso3, story_rank, title: `${country_iso3} ${story_rank}` }) as CountryTopStory
  const first = firstStories([story('FIN', 2), story('FIN', 1), story('TCD', 1)])
  expect([...first.values()].map((s) => s.title)).toEqual(['FIN 1', 'TCD 1'])
})
