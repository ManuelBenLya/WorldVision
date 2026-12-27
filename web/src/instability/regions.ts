import type { Country } from '../data/types'

/** West, south and east, north: what the map shows of a region. */
export type Bounds = [[number, number], [number, number]]

/**
 * The regions the index page can narrow to: the continents of the data (GeoNames, where
 * Russia is in Europe and Turkey in Asia). The bounds frame where most of its countries
 * are: Europe's leave out Siberia, or the rest would be tiny.
 */
export const REGIONS = [
  { key: 'africa', name: 'Africa', bounds: [[-19, -35], [52, 37]] }, // prettier-ignore
  { key: 'asia', name: 'Asia', bounds: [[26, -10], [146, 54]] }, // prettier-ignore
  { key: 'europe', name: 'Europe', bounds: [[-24, 35], [50, 70]] }, // prettier-ignore
  { key: 'north-america', name: 'North America', bounds: [[-165, 8], [-55, 70]] }, // prettier-ignore
  { key: 'south-america', name: 'South America', bounds: [[-82, -55], [-34, 13]] }, // prettier-ignore
  { key: 'oceania', name: 'Oceania', bounds: [[112, -47], [180, 1]] }, // prettier-ignore
] as const satisfies readonly { key: string; name: string; bounds: Bounds }[]

export type Region = (typeof REGIONS)[number]

/** Null for the whole world, also when the URL names no region. */
export function regionFromParam(param: string | null): Region | null {
  return REGIONS.find((r) => r.key === param) ?? null
}

export function inRegion<T extends { country_iso3: string }>(
  rows: T[],
  region: Region | null,
  countries: ReadonlyMap<string, Pick<Country, 'continent_name'>>,
): T[] {
  if (!region) return rows
  return rows.filter((r) => countries.get(r.country_iso3)?.continent_name === region.name)
}
