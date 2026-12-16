{#-
    The point of each country on the map, where a story the LLM places in a country with
    no event of its article there is drawn (ADR-0011): Natural Earth's label point, inside
    the country's main landmass (ref_country_label_points). Without one, the coordinates
    GDELT gives events it can only place in the whole country (action_geo_type 1), the
    most frequent pair in the map window. GDELT's are centroids, and some fall in the sea:
    the United Kingdom's is in the Irish Sea.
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
    c.country_iso3,
    c.country_name,
    case when lp.country_iso3 is not null then lp.lat else g.lat end as lat,
    case when lp.country_iso3 is not null then lp.lon else g.lon end as lon
from {{ ref('stg_reference__countries') }} as c
left join {{ ref('ref_country_label_points') }} as lp
    on c.country_iso3 = lp.country_iso3
left join ranked as g
    on c.country_iso3 = g.country_iso3
    and g.point_rank = 1
where lp.country_iso3 is not null
   or g.country_iso3 is not null
