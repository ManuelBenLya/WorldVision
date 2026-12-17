{#-
    News by country, day and news type, for the dashboard: how many map points (stories,
    the headlines about one event grouped together, ADR-0012) and headlines first appeared
    each UTC day. Built from mart_map_stories, which holds only the map window, so this
    table keeps the days that have left it: it is the only history of the news types.

    * Each run replaces only the days that have a whole day of the window before them
      (from the second day after the one the window starts on). A story counts on the day
      of its first article in the window: on the first day after the cut, stories that
      began before it would all be counted again, as new. Older days are never
      recomputed; full_refresh is off so that `dbt build --full-refresh -s fct_events+`
      cannot wipe them.
    * Replacing whole days, not keys: a story first counted as unclassified or as one
      country can move to another type or country when it is labelled, and its old key
      must go. Athena can only merge on unique keys, so the days are deleted by a
      pre-hook and the new rows appended, on both engines.
    * A story counts once, on the day of its first article (first_seen); a global story
      has no country.
-#}

{{
    config(
        materialized='incremental',
        incremental_strategy='append',
        full_refresh=false,
        pre_hook="{% if is_incremental() %}delete from {{ this }} where news_day > cast(({{ map_window_start() }}) + interval '1' day as date){% endif %}",
    )
}}

select
    cast(first_seen as date)              as news_day,
    country_iso3,
    news_type,
    news_type_name,
    -- cast: sum() of integers is HUGEINT in DuckDB
    cast(count(*) as bigint)              as stories,
    cast(sum(n_stories) as bigint)        as headlines
from {{ ref('mart_map_stories') }}
where news_type <> 'no_headline'
  and cast(first_seen as date) > cast(({{ map_window_start() }}) + interval '1' day as date)
group by 1, 2, 3, 4
