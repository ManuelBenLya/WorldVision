{#- Best fatality estimate per country and start date of the event. -#}

select
    country_iso3,
    date_start                                       as event_day,
    -- cast: sum() of integers is HUGEINT in DuckDB
    cast(sum(fatalities_best) as bigint)             as fatalities
from {{ ref('stg_ucdp__events') }}
where country_iso3 is not null
group by country_iso3, date_start
