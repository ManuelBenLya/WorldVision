{#-
    Every name of every first-level region (state, province, county) of Natural Earth as a
    lookup key (place_key), with the region's label point (ref_region_label_points). A key
    that names two regions of one country goes to the one it is the own name of (Blackpool
    lists Lancashire among its names, Lancashire is the region's name); when neither or
    both, it is left out: it cannot say which.
-#}

{{ config(materialized='table') }}

with names as (

    select distinct
        r.region_id,
        r.country_iso3,
        r.region_name,
        r.lat,
        r.lon,
        {{ place_key('n.name') }}                       as name_key,
        {{ place_key('r.region_name') }}                as own_key
    from {{ ref('ref_region_label_points') }} as r
    cross join unnest(split(r.names, '|')) as n (name)

),

-- Per key: how many regions it names, and how many of them it is the own name of.
counts as (

    select
        country_iso3,
        name_key,
        count(distinct region_id)                       as n_regions,
        count(distinct case when own_key = name_key then region_id end) as n_own
    from names
    group by 1, 2

)

select n.name_key, n.country_iso3, n.region_id, n.region_name, n.lat, n.lon
from names as n
join counts as c
    on n.country_iso3 = c.country_iso3
    and n.name_key = c.name_key
where n.name_key <> ''
  and (c.n_regions = 1 or (c.n_own = 1 and n.own_key = n.name_key))
