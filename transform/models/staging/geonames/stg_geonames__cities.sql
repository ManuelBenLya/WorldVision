{#-
    GeoNames' places of 1,000 people or more, from the newest monthly download, with the
    ISO-3 code of their country. Empty when the lake has no download yet: the map then
    places no story at the city its headline names.
-#}

{%- set files = env_var('WORLDVISION_DATA_DIR', '') ~ '/lake/bronze/geonames_cities/*/*.parquet' %}

{%- if lake_files_exist(files) %}

with cities as (

    select
        try_cast(geonameid as bigint)                   as geonameid,
        name                                            as place_name,
        asciiname                                       as ascii_name,
        alternatenames                                  as alternate_names,
        try_cast(latitude as double)                    as lat,
        try_cast(longitude as double)                   as lon,
        feature_code,
        country_code                                    as country_iso2,
        coalesce(try_cast(population as bigint), 0)     as population,
        "_snapshot"                                     as snapshot
    from {{ source('geonames', 'cities') }}

)

select
    c.geonameid,
    c.place_name,
    c.ascii_name,
    c.alternate_names,
    c.lat,
    c.lon,
    c.feature_code,
    k.country_iso3,
    c.population
from cities as c
join {{ ref('stg_reference__countries') }} as k
    on c.country_iso2 = k.country_iso2
where c.snapshot = (select max(snapshot) from cities)
  and c.geonameid is not null
  and c.lat is not null
  and c.lon is not null

{%- else %}

-- No GeoNames download in this lake yet (`worldvision geonames fetch`).
select
    cast(null as bigint)                                as geonameid,
    cast(null as varchar)                               as place_name,
    cast(null as varchar)                               as ascii_name,
    cast(null as varchar)                               as alternate_names,
    cast(null as double)                                as lat,
    cast(null as double)                                as lon,
    cast(null as varchar)                               as feature_code,
    cast(null as varchar)                               as country_iso3,
    cast(null as bigint)                                as population
where false

{%- endif %}
