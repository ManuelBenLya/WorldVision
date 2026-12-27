/** Rows of the serving tables, as the web app reads them (times in epoch ms, UTC). */

export type GeoPrecision = 'country' | 'region' | 'city'

export interface MapPoint {
  story_id: string
  title: string
  source_name: string | null
  n_outlets: number
  /** How many headlines the point stands for: the stories about the same event grouped
   *  into it (ADR-0012), 1 when it is alone. */
  n_stories: number
  importance: number
  /** What the story is about (ref_news_types, ADR-0011); three types colour the map. */
  news_type: string
  news_type_name: string
  /** The point's colour: the coloured type when an event between political actors confirms
   *  it, else null (grey). */
  map_colour: 'conflict' | 'protest' | 'cooperation' | null
  /** The topic its headline names (e.g. Air and missile strikes), when it agrees with the type. */
  topic_name: string | null
  location_name: string | null
  country_iso3: string | null
  geo_precision: GeoPrecision | null
  /** Where the point comes from: the city or region the headline names in the country
   *  the LLM named, an event in that country, that country's point, GDELT's primary event,
   *  or nowhere for a global story (ADR-0011). */
  geo_source: 'headline' | 'event' | 'country' | 'gdelt' | 'global'
  /** Null for a global story (world markets, the climate): it is listed, not drawn. */
  lat: number | null
  lon: number | null
  last_seen: number
}

/** A story with a point on the globe. */
export type PlacedPoint = MapPoint & { lat: number; lon: number }

export function hasPoint(p: MapPoint): p is PlacedPoint {
  return p.lat !== null && p.lon !== null
}

export interface StoryDetails extends Omit<MapPoint, 'last_seen'> {
  image_url: string | null
  source_url: string
  num_sources: number
  num_articles: number
  /** Who read the headline: the LLM, or the word list for a story not labelled yet. */
  colour_source: 'model' | 'rule'
  /** The CAMEO category of the story's primary event. */
  category_name: string | null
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

/** Another headline of a point that stands for several stories (ADR-0012). */
export interface StoryHeadline {
  story_id: string
  title: string
  source_url: string
  source_name: string | null
  n_outlets: number
  first_seen: number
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

/** Stories (map points) and headlines per country, UTC day of first appearance and news
 *  type (srv_country_daily_news): the dashboard's data. */
export interface CountryDayNews {
  news_day: number
  /** Null for a global story. */
  country_iso3: string | null
  news_type: string
  news_type_name: string
  stories: number
  headlines: number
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

/** Probability of at least 25 deaths in organised violence, that month or the next. */
export interface CountryViolenceRisk {
  country_iso3: string
  month_start: number
  /** 0 to 1. */
  violence_risk: number
  deaths_3m: number
  deaths_12m: number
  political_stability: number
  stability_year: number
}

/** Distinct articles about physical violence over the index's latest 7 days. */
export interface CountryViolenceArticles {
  country_iso3: string
  date_day: number
  violence_articles_7d: number
}

export interface CountryTopStory {
  country_iso3: string
  story_rank: number
  top_driver: Driver | null
  story_id: string
  title: string
  source_name: string | null
  source_url: string
  news_type: string
  importance: number
}
