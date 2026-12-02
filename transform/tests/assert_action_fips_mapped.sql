{#-
    Watches GDELT FIPS codes that resolve to no ISO-3 and are not listed as "non-country"
    (oceans…). When a new one appears, add it to ref_fips_overrides or
    ref_fips_non_country. Warning only: it must not stop the pipeline.
-#}
{{ config(severity='warn') }}

select
    action_geo_country_fips,
    any_value(action_geo_full_name) as example_location,
    count(*)                        as events
from {{ ref('fct_events') }}
where action_geo_country_fips is not null
  and action_country_iso3 is null
  and action_geo_country_fips not in (select fips from {{ ref('ref_fips_non_country') }})
group by 1
