{#-
    Every name of every GeoNames city as a lookup key (place_key): its name, its ASCII name
    and its other names, in any language written in Latin letters (other scripts get an
    empty key and are left out). One row per key, country and city: a key can name several
    cities of a country (Springfield), which int_map__headline_places tells apart.
-#}

{{ config(materialized='table') }}

with cities as (

    select * from {{ ref('stg_geonames__cities') }}

),

names as (

    select geonameid, place_name as name from cities
    union all
    select geonameid, ascii_name from cities
    union all
    select c.geonameid, a.alternate_name
    from cities as c
    cross join unnest(split(c.alternate_names, ',')) as a (alternate_name)
    where c.alternate_names is not null

),

keyed as (

    select distinct geonameid, {{ place_key('name') }} as name_key
    from names
    where name is not null

)

select
    k.name_key,
    c.country_iso3,
    c.geonameid,
    c.place_name,
    c.lat,
    c.lon,
    c.population
from keyed as k
join cities as c
    on k.geonameid = c.geonameid
where k.name_key <> ''
