{#-
    The point of each country on the map: the coordinates GDELT gives events it can only
    place in the whole country (action_geo_type 1), the most frequent pair in the map
    window. A story the LLM places in a country where its article has no event goes here
    (ADR-0011).
-#}

{{ config(materialized='table') }}

with points as (

    select
        action_country_iso3                             as country_iso3,
        action_geo_lat                                  as lat,
        action_geo_long                                 as lon,
        count(*)                                        as n_events
    from {{ ref('int_events__categorized') }}
    where date_added > {{ map_window_start() }}
      and action_geo_type = 1
      and action_country_iso3 is not null
      and action_geo_lat is not null
      and action_geo_long is not null
    group by 1, 2, 3

),

-- A subquery instead of QUALIFY, which Athena does not support.
ranked as (

    select
        *,
        row_number() over (
            partition by country_iso3
            order by n_events desc, lat, lon
        )                                               as point_rank
    from points

)

select
    r.country_iso3,
    c.country_name,
    r.lat,
    r.lon
from ranked as r
join {{ ref('stg_reference__countries') }} as c
    on r.country_iso3 = c.country_iso3
where r.point_rank = 1
