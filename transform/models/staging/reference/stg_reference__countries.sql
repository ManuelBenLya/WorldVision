{#-
    GeoNames countries.
    Known trap: the CSV holds the literal "NA" (Namibia's ISO-2 and North America's
    continent code) and the seed loader reads it as NULL.
    We rebuild it explicitly. See docs/data-quality.md.
-#}

select
    iso3                                                        as country_iso3,
    coalesce(iso2, case when iso3 = 'NAM' then 'NA' end)        as country_iso2,
    iso_numeric                                                 as country_iso_numeric,
    nullif(fips, '')                                            as fips_code,
    country_name,
    nullif(capital, '')                                         as capital,
    area_km2,
    population,
    coalesce(continent_code, 'NA')                              as continent_code
from {{ ref('ref_countries') }}
