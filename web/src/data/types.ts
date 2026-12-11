/** Rows of the serving tables, as the web app reads them (times in epoch ms, UTC). */

export type GeoPrecision = 'country' | 'region' | 'city'

export interface MapPoint {
  story_id: string
  title: string
  source_name: string | null
  n_outlets: number
  importance: number
  category_key: string | null
  category_name: string | null
  /** The topic its headline names (e.g. Air and missile strikes); null for other news (ADR-0008). */
  topic_name: string | null
  location_name: string | null
  country_iso3: string | null
  geo_precision: GeoPrecision | null
  lat: number
  lon: number
  last_seen: number
}

export interface StoryDetails extends Omit<MapPoint, 'last_seen'> {
  image_url: string | null
  source_url: string
  num_sources: number
  num_articles: number
  event_code: string | null
  event_description: string | null
  root_description: string | null
  tone: number | null
  actor1_name: string | null
  actor2_name: string | null
  persons_raw: string | null
  organizations_raw: string | null
  first_seen: number
  last_seen: number
}

export interface StoryEvent {
  story_id: string
  event_id: number
  date_added: number
  event_code: string | null
  event_description: string | null
  category_name: string | null
  quad_class: number | null
  goldstein_scale: number | null
  actor1_name: string | null
  actor2_name: string | null
  location_name: string | null
  num_sources: number | null
  num_articles: number | null
  avg_tone: number | null
}

export interface Country {
  country_iso3: string
  country_iso2: string | null
  country_iso_numeric: string | null
  country_name: string
  continent_name: string | null
  population: number | null
}

export interface CountryDay {
  country_iso3: string
  event_day: number
  total_events: number
  total_articles: number
  protest_events: number
  armed_violence_events: number
  coercion_events: number
  threat_events: number
  diplomacy_events: number
  cooperation_events: number
  formal_agreement_events: number
  conflict_events: number
  weighted_avg_tone: number | null
}

export type Driver = 'conflict' | 'protest' | 'sentiment'

export interface CountryIndex {
  country_iso3: string
  date_day: number
  incidents_7d: number | null
  conflict_pillar: number | null
  protest_pillar: number | null
  sentiment_pillar: number | null
  escalation_score: number | null
  baseline_risk: number | null
  instability_score: number | null
  score_delta: number | null
  fatalities_365d: number | null
  top_driver: Driver | null
}

export interface CountryTopStory {
  country_iso3: string
  story_rank: number
  top_driver: Driver | null
  story_id: string
  title: string
  source_name: string | null
  source_url: string
  category_key: string | null
  importance: number
}
