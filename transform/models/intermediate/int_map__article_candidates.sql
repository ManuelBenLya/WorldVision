{#-
    For each map article and colour (conflict, protest, cooperation): its best event of
    that colour between political actors. An LLM's class picks one of them (ADR-0009,
    applied in mart_map_stories), and an article with none cannot take that colour.

    The window, the actor test and the ranking of events are int_map__articles':
    root events first, then coverage.
-#}

{{ config(materialized='table') }}

with window_events as (

    select
        e.*,
        {{ colour_group('e.category_key') }}            as colour
    from {{ ref('int_events__categorized') }} as e
    where e.date_added > {{ map_window_start() }}
      and not e.is_backdated
      and e.action_geo_lat is not null
      and e.action_geo_long is not null
      and e.source_url is not null
      and {{ political_actors('e') }}

),

-- A subquery instead of QUALIFY, which Athena does not support.
ranked as (

    select
        *,
        row_number() over (
            partition by source_url, colour
            order by is_root_event desc, num_articles desc, num_sources desc, event_id
        )                                               as event_rank
    from window_events
    where colour is not null

)

select
    source_url,
    colour,
    event_id,
    event_code,
    event_description,
    root_description,
    category_key,
    category_name,
    quad_class,
    goldstein_scale,
    avg_tone,
    actor1_name,
    actor2_name,
    action_geo_type,
    action_geo_full_name,
    action_country_iso3,
    action_geo_lat,
    action_geo_long
from ranked
where event_rank = 1
