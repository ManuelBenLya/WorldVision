{#-
    Where each map article's events happen: for each article and country, its best event
    there (place = 'any'), and its best event of each colour between political actors
    there (place = conflict, protest or cooperation). mart_map_stories puts a story the LLM
    placed in a country on one of these events (ADR-0011); when the article has none
    there, on the country's point (int_map__country_points).

    Best = the most precise place (a city or landmark, then a region, then the whole
    country), then the root event, then coverage. The window and the actor test are
    int_map__articles'.
-#}

{{ config(materialized='table') }}

with window_events as (

    select
        e.*,
        case
            when e.action_geo_type in (3, 4) then 3
            when e.action_geo_type in (2, 5) then 2
            else 1
        end                                             as precision_rank,
        case
            when {{ political_actors('e') }} then {{ colour_group('e.category_key') }}
        end                                             as political_colour
    from {{ ref('int_events__categorized') }} as e
    where e.date_added > {{ map_window_start() }}
      and not e.is_backdated
      and e.action_geo_lat is not null
      and e.action_geo_long is not null
      and e.action_country_iso3 is not null
      and e.source_url is not null

),

places as (

    select *, 'any' as place from window_events
    union all
    select *, political_colour as place from window_events where political_colour is not null

),

-- A subquery instead of QUALIFY, which Athena does not support.
ranked as (

    select
        *,
        row_number() over (
            partition by source_url, action_country_iso3, place
            order by precision_rank desc, is_root_event desc, num_articles desc,
                     num_sources desc, event_id
        )                                               as event_rank
    from places

)

select
    source_url,
    action_country_iso3,
    place,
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
    action_geo_lat,
    action_geo_long
from ranked
where event_rank = 1
