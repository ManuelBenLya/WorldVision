{#-
    Country instability index. Grain: country × day, each row summarizing the 7 days that
    end on that day. Formulas and parameters: docs/index-methodology.md.

    v1 without UCDP yet: baseline_risk uses structural fragility only and
    has_lethality is false.
-#}

{%- set n_windows = var('baseline_windows') %}

with signals as (

    select * from {{ ref('int_country_daily_signals') }}

),

bounds as (

    select min(event_day) as first_day, max(event_day) as last_day from signals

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
        conflict_7d / nullif(incidents_7d, 0)                as conflict_share,
        protest_7d / nullif(incidents_7d, 0)                 as protest_share,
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
        (w.conflict_share - b.conflict_mu) / greatest(
            b.conflict_sd,
            sqrt(b.conflict_mu * (1 - b.conflict_mu) / nullif(w.incidents_7d, 0)),
            {{ var('rate_sigma_floor') }}
        )                                        as conflict_z,
        (w.protest_share - b.protest_mu) / greatest(
            b.protest_sd,
            sqrt(b.protest_mu * (1 - b.protest_mu) / nullif(w.incidents_7d, 0)),
            {{ var('rate_sigma_floor') }}
        )                                        as protest_z,
        -- negative sign: falling Goldstein or tone means deterioration
        -0.5 * (
            (w.goldstein - b.goldstein_mu)
                / greatest(b.goldstein_sd, {{ var('sentiment_sigma_floor') }})
            + (w.tone - b.tone_mu)
                / greatest(b.tone_sd, {{ var('sentiment_sigma_floor') }})
        )                                        as sentiment_z
    from windows as w
    inner join baseline as b
        on w.country_iso3 = b.country_iso3 and w.date_day = b.date_day

),

pillars as (

    select
        *,
        {%- for p in ['conflict', 'protest', 'sentiment'] %}
        case when coverage_ok then
            100 * least(greatest({{ p }}_z, 0), {{ var('z_max') }}) / {{ var('z_max') }}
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

-- Latest WGI estimate not after the day's year.
stability as (

    select e.country_iso3, e.date_day, i.value as political_stability
    from escalation as e
    inner join {{ ref('stg_worldbank__indicators') }} as i
        on e.country_iso3 = i.country_iso3
       and i.indicator_id = 'GOV_WGI_PV.EST'
       and i.year <= extract(year from e.date_day)
    qualify row_number() over (
        partition by e.country_iso3, e.date_day order by i.year desc
    ) = 1

),

fragility as (

    select
        country_iso3,
        date_day,
        political_stability,
        100 * percent_rank() over (partition by date_day order by -political_stability)
                                                 as baseline_risk
    from stability

),

scored as (

    select
        e.*,
        f.political_stability,
        f.baseline_risk,
        {{ var('weight_escalation') }} * e.escalation_score
        + (1 - {{ var('weight_escalation') }}) * f.baseline_risk as instability_score
    from escalation as e
    left join fragility as f
        on e.country_iso3 = f.country_iso3 and e.date_day = f.date_day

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
    baseline_risk,
    false                                        as has_lethality,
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
