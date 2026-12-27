import { expect, it } from 'vitest'
import { inRegion, regionFromParam, REGIONS } from './regions'

const countries = new Map([
  ['NGA', { continent_name: 'Africa' }],
  ['UKR', { continent_name: 'Europe' }],
  ['XKX', { continent_name: null }],
])
const rows = ['UKR', 'NGA', 'XKX', 'ZZZ'].map((country_iso3) => ({ country_iso3 }))

it('reads the region of the URL, or the whole world', () => {
  for (const region of REGIONS) expect(regionFromParam(region.key)).toBe(region)
  expect(regionFromParam(null)).toBeNull()
  expect(regionFromParam('atlantis')).toBeNull()
})

it('keeps the countries of the region, and every country without one', () => {
  expect(inRegion(rows, regionFromParam('africa'), countries)).toEqual([{ country_iso3: 'NGA' }])
  expect(inRegion(rows, regionFromParam('oceania'), countries)).toEqual([])
  expect(inRegion(rows, null, countries)).toBe(rows)
})
