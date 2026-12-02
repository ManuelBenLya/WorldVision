{#-
    Bridge from FIPS 10-4 (used by GDELT geolocation) to ISO-3 (used by everything else).
    Main source: GeoNames. Manual fixes in the ref_fips_overrides seed take priority.
-#}

with geonames as (

    select fips_code, country_iso3, 'geonames' as mapping_source
    from {{ ref('stg_reference__countries') }}
    where fips_code is not null

),

overrides as (

    select fips as fips_code, iso3 as country_iso3, 'manual_override' as mapping_source
    from {{ ref('ref_fips_overrides') }}

),

unioned as (

    select * from overrides
    union all
    select * from geonames
    where fips_code not in (select fips_code from overrides)

)

select * from unioned
