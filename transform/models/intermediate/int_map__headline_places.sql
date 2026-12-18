{#-
    Where in its country a map story happens, from the city and region an LLM read in its
    headline (enrichment/headlines.py, ADR-0011): GDELT places an article's events wherever
    a sentence points, and can miss the city the headline names.

    The city is looked up among GeoNames' places of that country (int_places__city_names),
    the region among Natural Earth's (int_places__region_names), by the place_key of their
    names. Several cities with the name (Springfield): the one nearest the region the LLM
    gave, else the most populous. No city found: the region's label point. Neither found:
    no row, and the map places the story as before (mart_map_stories).

    A "city" that is the name of a region of the country is the region, unless a city of
    100,000 people or more has the name (big_city): a headline about "Louisiana" means the
    state, not the town of 3,000 in Missouri; one about "New York" means the city.
-#}

{%- set big_city = 100000 %}

with labels as (

    select
        story_key,
        country_iso3,
        {{ place_key('city') }}                         as city_key,
        {{ place_key('region') }}                       as region_key
    from {{ ref('stg_enrichment__headline_labels') }}
    where country_iso3 is not null
      and (city is not null or region is not null)

),

regions as (

    select l.story_key, r.region_name, r.lat, r.lon
    from labels as l
    join {{ ref('int_places__region_names') }} as r
        on l.country_iso3 = r.country_iso3
        and l.region_key = r.name_key

),

-- The "city" read as the name of a region of the country.
city_regions as (

    select l.story_key, r.region_name, r.lat, r.lon
    from labels as l
    join {{ ref('int_places__region_names') }} as r
        on l.country_iso3 = r.country_iso3
        and l.city_key = r.name_key

),

-- A subquery instead of QUALIFY, which Athena does not support.
cities as (

    select *
    from (
        select
            l.story_key,
            c.geonameid,
            c.place_name,
            c.lat,
            c.lon,
            c.population,
            row_number() over (
                partition by l.story_key
                order by
                    -- The distance's square in degrees, a longitude degree shrunk by the
                    -- latitude: enough to rank the cities near a region.
                    case
                        when r.story_key is null then 0
                        else power(c.lat - r.lat, 2)
                            + power((c.lon - r.lon) * cos(radians(r.lat)), 2)
                    end,
                    c.population desc,
                    c.geonameid
            )                                           as city_rank
        from labels as l
        join {{ ref('int_places__city_names') }} as c
            on l.country_iso3 = c.country_iso3
            and l.city_key = c.name_key
        left join regions as r
            on l.story_key = r.story_key
    ) as ranked
    where city_rank = 1

),

-- The city, unless it is a small one named like a region; else the region, else the
-- "city" read as a region.
picked as (

    select
        l.story_key,
        case
            when c.story_key is not null
                and (cr.story_key is null or c.population >= {{ big_city }}) then 'city'
            when r.story_key is not null then 'region'
            when cr.story_key is not null then 'city_region'
        end                                             as pick,
        c.geonameid,
        c.place_name                                    as city_name,
        c.lat                                           as city_lat,
        c.lon                                           as city_lon,
        r.region_name,
        r.lat                                           as region_lat,
        r.lon                                           as region_lon,
        cr.region_name                                  as city_region_name,
        cr.lat                                          as city_region_lat,
        cr.lon                                          as city_region_lon
    from labels as l
    left join cities as c
        on l.story_key = c.story_key
    left join regions as r
        on l.story_key = r.story_key
    left join city_regions as cr
        on l.story_key = cr.story_key

)

select
    story_key,
    case pick when 'city' then 'city' else 'region' end                 as place_precision,
    case pick when 'city' then geonameid end                            as geonameid,
    case pick
        when 'city' then city_name
        when 'region' then region_name
        else city_region_name
    end                                                                 as place_name,
    case pick when 'city' then city_lat when 'region' then region_lat else city_region_lat end
                                                                        as lat,
    case pick when 'city' then city_lon when 'region' then region_lon else city_region_lon end
                                                                        as lon
from picked
where pick is not null
