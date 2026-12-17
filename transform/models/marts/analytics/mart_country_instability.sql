{#-
    Country instability index. Grain: country × day, each row summarizing the 7 days that
    end on that day. Formulas and parameters: docs/index-methodology.md.

    baseline_risk combines lethal violence (UCDP) and structural fragility (World Bank).
-#}

{%- set n_windows = var('baseline_windows') %}

with signals as (

    select * from {{ ref('int_country_daily_signals') }}

),

-- The last complete day. The daily build runs at 03:25 UTC, when the current day holds
-- about 3 hours of news: its window would mix six days with a fraction of one, and the
-- ranking moved by 3 places on average (docs/data-quality.md item 29). The latest day
-- counts only when data ingested after its end shows it is over (a backfill, the CI
-- fixtures); otherwise the day before it is the last. The last 15-minute file of a day
-- can be ingested a few minutes before midnight, so "ingested after its end" cannot be
-- required of the day before.
latest as (

    select event_day as latest_day, max(max_ingested_at) as latest_ingested_at
    from signals
    where event_day = (select max(event_day) from signals)
    group by event_day

),

bounds as (

    select
        (select min(event_day) from signals)                            as first_day,
        case
            when l.latest_ingested_at
                >= cast({{ dbt.dateadd('day', 1, 'l.latest_day') }} as timestamp)
                then l.latest_day
            else cast({{ dbt.dateadd('day', -1, 'l.latest_day') }} as date)
        end                                                             as last_day
    from latest as l

),

-- Dense calendar: a quiet day must count as zero, not be skipped by the window.
spine as (

    select c.country_iso3, d.date_day
    from (select distinct country_iso3 from signals) as c
    cross join {{ ref('dim_date') }} as d
    cross join bounds as b
    where d.date_day between b.first_day and b.last_day

),

dense as (

    select
        s.country_iso3,
        s.date_day,
        row_number() over (partition by s.country_iso3 order by s.date_day) as day_index,
        coalesce(g.incidents, 0)                 as incidents,
        coalesce(g.conflict_incidents, 0)        as conflict_incidents,
        coalesce(g.protest_incidents, 0)         as protest_incidents,
        coalesce(g.articles, 0)                  as articles,
        coalesce(g.goldstein_x_articles, 0)      as goldstein_x_articles,
        coalesce(g.tone_x_articles, 0)           as tone_x_articles
    from spine as s
    left join signals as g
        on s.country_iso3 = g.country_iso3 and s.date_day = g.event_day

),

rolling as (

    select
        country_iso3,
        date_day,
        day_index,
        sum(incidents) over w                    as incidents_7d,
        sum(conflict_incidents) over w           as conflict_7d,
        sum(protest_incidents) over w            as protest_7d,
        sum(articles) over w                     as articles_7d,
        sum(goldstein_x_articles) over w         as goldstein_x_7d,
        sum(tone_x_articles) over w              as tone_x_7d
    from dense
    window w as (
        partition by country_iso3 order by date_day rows between 6 preceding and current row
    )

),

windows as (

    select
        country_iso3,
        date_day,
        day_index,
        cast(incidents_7d as bigint)                         as incidents_7d,
        -- cast: an integer division would truncate to 0 in Trino
        cast(conflict_7d as double) / nullif(incidents_7d, 0) as conflict_share,
        cast(protest_7d as double) / nullif(incidents_7d, 0)  as protest_share,
        goldstein_x_7d / nullif(articles_7d, 0)              as goldstein,
        tone_x_7d / nullif(articles_7d, 0)                   as tone,
        day_index >= 7 and incidents_7d >= {{ var('min_window_events') }} as has_volume
    from rolling

),

-- Previous non-overlapping windows of the same country: those ending 7, 14, … days before.
baseline as (

    select
        a.country_iso3,
        a.date_day,
        count(b.date_day)                        as baseline_n,
        avg(b.conflict_share)                    as conflict_mu,
        stddev_samp(b.conflict_share)            as conflict_sd,
        avg(b.protest_share)                     as protest_mu,
        stddev_samp(b.protest_share)             as protest_sd,
        avg(b.goldstein)                         as goldstein_mu,
        stddev_samp(b.goldstein)                 as goldstein_sd,
        avg(b.tone)                              as tone_mu,
        stddev_samp(b.tone)                      as tone_sd
    from windows as a
    left join windows as b
        on a.country_iso3 = b.country_iso3
       and b.has_volume
       and a.day_index - b.day_index between 7 and {{ 7 * n_windows }}
       and mod(a.day_index - b.day_index, 7) = 0
    group by a.country_iso3, a.date_day

),

z as (

    select
        w.country_iso3,
        w.date_day,
        w.incidents_7d,
        w.conflict_share,
        w.protest_share,
        w.goldstein,
        w.tone,
        b.baseline_n,
        w.has_volume and b.baseline_n >= {{ var('baseline_min_windows') }} as coverage_ok,
        -- greatest() ignores NULLs in DuckDB and returns NULL in Trino: a missing term
        -- falls back to the floor, which is what DuckDB did.
        (w.conflict_share - b.conflict_mu) / greatest(
            coalesce(b.conflict_sd, {{ var('rate_sigma_floor') }}),
            coalesce(
                sqrt(b.conflict_mu * (1 - b.conflict_mu) / nullif(w.incidents_7d, 0)),
                {{ var('rate_sigma_floor') }}
            ),
            {{ var('rate_sigma_floor') }}
        )                                        as conflict_z,
        (w.protest_share - b.protest_mu) / greatest(
            coalesce(b.protest_sd, {{ var('rate_sigma_floor') }}),
            coalesce(
                sqrt(b.protest_mu * (1 - b.protest_mu) / nullif(w.incidents_7d, 0)),
                {{ var('rate_sigma_floor') }}
            ),
            {{ var('rate_sigma_floor') }}
        )                                        as protest_z,
        -- negative sign: falling Goldstein or tone means deterioration
        -0.5 * (
            (w.goldstein - b.goldstein_mu)
                / greatest(
                    coalesce(b.goldstein_sd, {{ var('sentiment_sigma_floor') }}),
                    {{ var('sentiment_sigma_floor') }}
                )
            + (w.tone - b.tone_mu)
                / greatest(
                    coalesce(b.tone_sd, {{ var('sentiment_sigma_floor') }}),
                    {{ var('sentiment_sigma_floor') }}
                )
        )                                        as sentiment_z
    from windows as w
    inner join baseline as b
        on w.country_iso3 = b.country_iso3 and w.date_day = b.date_day

),

pillars as (

    select
        *,
        {#- coalesce: a NULL z counts as 0, as DuckDB's greatest() did -#}
        {%- for p in ['conflict', 'protest', 'sentiment'] %}
        case when coverage_ok then
            100 * least(greatest(coalesce({{ p }}_z, 0), 0), {{ var('z_max') }}) / {{ var('z_max') }}
        end                                      as {{ p }}_pillar{{ ',' if not loop.last }}
        {%- endfor %}
    from z

),

escalation as (

    select
        *,
        {{ var('weight_conflict') }} * conflict_pillar
        + {{ var('weight_protest') }} * protest_pillar
        + {{ var('weight_sentiment') }} * sentiment_pillar as escalation_score
    from pillars

),

-- Latest WGI estimate not after the day's year. Subqueries instead of QUALIFY, which
-- Athena does not support.
stability as (

    select country_iso3, date_day, political_stability
    from (
        select
            e.country_iso3,
            e.date_day,
            i.value                              as political_stability,
            row_number() over (
                partition by e.country_iso3, e.date_day order by i.year desc
            )                                    as estimate_rank
        from escalation as e
        inner join {{ ref('stg_worldbank__indicators') }} as i
            on e.country_iso3 = i.country_iso3
           and i.indicator_id = 'GOV_WGI_PV.EST'
           and i.year <= extract(year from e.date_day)
    ) as estimates
    where estimate_rank = 1

),

fragility as (

    select
        country_iso3,
        date_day,
        political_stability,
        100 * percent_rank() over (partition by date_day order by -political_stability)
                                                 as fragility_rank
    from stability

),

-- Without any UCDP data, lethality is unknown. With it, a country with no events has zero.
fatalities as (

    select
        s.country_iso3,
        s.date_day,
        cast(coalesce(sum(u.fatalities), 0) as bigint) as fatalities_365d
    from spine as s
    left join {{ ref('int_ucdp__country_daily_fatalities') }} as u
        on s.country_iso3 = u.country_iso3
       and u.event_day <= s.date_day
       and u.event_day > {{ dbt.dateadd('day', -365, 's.date_day') }}
    where exists (select 1 from {{ ref('stg_ucdp__events') }})
    group by s.country_iso3, s.date_day

),

-- Latest World Bank population not after the day's year; GeoNames as fallback.
population as (

    select country_iso3, date_day, population
    from (
        select
            s.country_iso3,
            s.date_day,
            coalesce(i.value, c.population)      as population,
            row_number() over (
                partition by s.country_iso3, s.date_day order by i.year desc nulls last
            )                                    as estimate_rank
        from spine as s
        left join {{ ref('stg_worldbank__indicators') }} as i
            on s.country_iso3 = i.country_iso3
           and i.indicator_id = 'SP.POP.TOTL'
           and i.year <= extract(year from s.date_day)
        left join {{ ref('dim_country') }} as c
            on s.country_iso3 = c.country_iso3
    ) as estimates
    where estimate_rank = 1

),

lethality as (

    select
        f.country_iso3,
        f.date_day,
        f.fatalities_365d,
        100000.0 * f.fatalities_365d / p.population    as fatalities_per_100k,
        100 * percent_rank() over (
            partition by f.date_day
            -- Below the threshold a country ranks like one with no deaths: otherwise, with
            -- most countries at zero, a handful of deaths ranks above two thirds of them.
            order by case
                when f.fatalities_365d >= {{ var('lethality_min_fatalities') }}
                    then f.fatalities_365d / p.population
                else 0
            end
        )                                              as lethality_rank
    from fatalities as f
    inner join population as p
        on f.country_iso3 = p.country_iso3 and f.date_day = p.date_day
    where p.population > 0

),

-- Weights are renormalized over the terms available.
risk as (

    select
        s.country_iso3,
        s.date_day,
        f.political_stability,
        l.fatalities_365d,
        l.fatalities_per_100k,
        l.lethality_rank is not null             as has_lethality,
        (
            {{ var('weight_lethality') }} * coalesce(l.lethality_rank, 0)
            + (1 - {{ var('weight_lethality') }}) * coalesce(f.fragility_rank, 0)
        ) / nullif(
            case when l.lethality_rank is null then 0 else {{ var('weight_lethality') }} end
            + case when f.fragility_rank is null then 0 else 1 - {{ var('weight_lethality') }} end,
            0
        )                                        as baseline_risk
    from spine as s
    left join fragility as f
        on s.country_iso3 = f.country_iso3 and s.date_day = f.date_day
    left join lethality as l
        on s.country_iso3 = l.country_iso3 and s.date_day = l.date_day

),

scored as (

    select
        e.*,
        r.political_stability,
        r.fatalities_365d,
        r.fatalities_per_100k,
        r.has_lethality,
        r.baseline_risk,
        {{ var('weight_escalation') }} * e.escalation_score
        + (1 - {{ var('weight_escalation') }}) * r.baseline_risk as instability_score
    from escalation as e
    left join risk as r
        on e.country_iso3 = r.country_iso3 and e.date_day = r.date_day

)

select
    country_iso3,
    date_day,
    incidents_7d,
    coalesce(coverage_ok, false)                 as coverage_ok,
    cast(baseline_n as bigint)                   as baseline_windows,
    conflict_share,
    protest_share,
    goldstein,
    tone,
    conflict_pillar,
    protest_pillar,
    sentiment_pillar,
    escalation_score,
    political_stability,
    fatalities_365d,
    fatalities_per_100k,
    baseline_risk,
    has_lethality,
    instability_score,
    instability_score - lag(instability_score, 7) over (
        partition by country_iso3 order by date_day
    )                                            as score_delta,
    case
        when escalation_score > 0 then
            case greatest(
                    {{ var('weight_conflict') }} * conflict_pillar,
                    {{ var('weight_protest') }} * protest_pillar,
                    {{ var('weight_sentiment') }} * sentiment_pillar
                 )
                when {{ var('weight_conflict') }} * conflict_pillar then 'conflict'
                when {{ var('weight_protest') }} * protest_pillar then 'protest'
                else 'sentiment'
            end
    end                                          as top_driver
from scored
