select
    country_iso3,
    country_iso2,
    country_iso_numeric,
    country_name,
    capital,
    continent_code,
    case continent_code
        when 'AF' then 'Africa'
        when 'AN' then 'Antarctica'
        when 'AS' then 'Asia'
        when 'EU' then 'Europe'
        when 'NA' then 'North America'
        when 'OC' then 'Oceania'
        when 'SA' then 'South America'
    end                                         as continent_name,
    population,
    area_km2
from {{ ref('stg_reference__countries') }}
