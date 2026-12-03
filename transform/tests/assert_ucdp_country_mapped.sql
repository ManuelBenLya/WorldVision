{#- A new Gleditsch-Ward code must be added to seeds/ref_gw_to_iso3.csv. -#}
{{ config(severity='warn') }}

select gw_code, country_name, count(*) as events
from {{ ref('stg_ucdp__events') }}
where country_iso3 is null
  and date_start >= date '2024-01-01'
group by gw_code, country_name
