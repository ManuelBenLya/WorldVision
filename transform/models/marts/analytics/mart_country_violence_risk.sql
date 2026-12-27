{#-
    Violence risk: the probability that at least 25 people die in organised violence in a
    country this month or the next. Grain: country × month. Formula, test and limits:
    docs/index-methodology.md. It uses no news, only what was published by that month:
    UCDP's deaths up to two months before and the World Bank estimate of two years before.
-#}

with deaths as (

    -- Events that span several months are left out, as when the formula was fitted.
    select
        country_iso3,
        cast(date_trunc('month', date_start) as date) as month_start,
        fatalities_best
    from {{ ref('stg_ucdp__events') }}
    where country_iso3 is not null
      and date_trunc('month', date_start) = date_trunc('month', date_end)

),

-- UCDP's last published month. A month is scored once the deaths of two months before are
-- out: if UCDP is late, the last score stays instead of counting the missing month as calm.
published as (

    select max(month_start) as last_month from deaths

),

latest as (

    select
        least(
            cast(date_trunc('month', current_date) as date),
            cast({{ dbt.dateadd('month', 2, 'last_month') }} as date)
        )                                             as latest_month
    from published
    where last_month is not null

),

months as (

    select distinct d.month_start
    from {{ ref('dim_date') }} as d
    cross join latest as l
    where d.month_start <= l.latest_month
      and d.month_start > cast({{ dbt.dateadd('month', -1 * var('risk_months'), 'l.latest_month') }} as date)

),

-- The latest estimate at least two years old: a newer one was not published yet. A
-- subquery instead of QUALIFY, which Athena does not support.
stability as (

    select country_iso3, month_start, political_stability, stability_year
    from (
        select
            i.country_iso3,
            m.month_start,
            i.value                                   as political_stability,
            i.year                                    as stability_year,
            row_number() over (
                partition by i.country_iso3, m.month_start order by i.year desc
            )                                         as estimate_rank
        from months as m
        inner join {{ ref('stg_worldbank__indicators') }} as i
            on i.indicator_id = 'GOV_WGI_PV.EST'
           and i.value is not null
           and i.year <= extract(year from m.month_start) - 2
    ) as estimates
    where estimate_rank = 1

),

terms as (

    select
        s.country_iso3,
        s.month_start,
        s.political_stability,
        s.stability_year,
        cast(coalesce(sum(
            case when d.month_start >= {{ dbt.dateadd('month', -4, 's.month_start') }}
                then d.fatalities_best end
        ), 0) as bigint)                              as deaths_3m,
        cast(coalesce(sum(d.fatalities_best), 0) as bigint) as deaths_12m
    from stability as s
    left join deaths as d
        on s.country_iso3 = d.country_iso3
       and d.month_start >= {{ dbt.dateadd('month', -13, 's.month_start') }}
       and d.month_start <= {{ dbt.dateadd('month', -2, 's.month_start') }}
    group by s.country_iso3, s.month_start, s.political_stability, s.stability_year

)

select
    country_iso3,
    month_start,
    1 / (1 + exp(-(
        {{ var('risk_intercept') }}
        + {{ var('risk_weight_deaths_3m') }} * ln(1 + deaths_3m)
        + {{ var('risk_weight_deaths_12m') }} * ln(1 + deaths_12m)
        - {{ var('risk_weight_stability') }} * political_stability
    )))                                               as violence_risk,
    deaths_3m,
    deaths_12m,
    political_stability,
    stability_year
from terms
