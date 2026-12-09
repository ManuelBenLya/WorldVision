{#-
    Inputs of the instability index per country and publication day, counted in
    **incidents**: events sharing (code, actors, location, country, day) are one
    syndicated fact, not several (ADR-0005 §5).

    Incremental by day: a day is recomputed whole whenever fct_events received rows for
    it, because deduplication needs all of that day's events.
-#}

-- The ref below sits inside is_incremental(), where dbt cannot infer it:
-- depends_on: {{ ref('fct_events') }}

{{
    config(
        materialized='incremental',
        unique_key=['country_iso3', 'event_day'],
        incremental_strategy=upsert_strategy(),
    )
}}

with events as (

    select *
    from {{ ref('int_events__categorized') }}
    where not is_backdated
      and action_country_iso3 is not null
    {% if is_incremental() %}
      and date_added_day in (
          select distinct date_added_day
          from {{ ref('fct_events') }}
          where ingested_at > (
              select coalesce(max(max_ingested_at), timestamp '1970-01-01 00:00:00')
                     - interval '{{ var("incremental_lookback_hours") }}' hour
              from {{ this }}
          )
          {{ recent_partitions_filter('date_added_day') }}
      )
      {{ recent_partitions_filter('date_added_day') }}
    {% endif %}

),

incidents as (

    select
        action_country_iso3                          as country_iso3,
        date_added_day                               as event_day,
        -- CAMEO roots 15-20 (coercion, armed violence) and 14 (protest)
        max(case when category_key in ('coercion', 'armed_violence') then 1 else 0 end) as is_conflict,
        max(case when category_key = 'protest' then 1 else 0 end)                       as is_protest,
        sum(num_articles)                            as articles,
        sum(goldstein_scale * num_articles)          as goldstein_x_articles,
        sum(avg_tone * num_articles)                 as tone_x_articles,
        max(ingested_at)                             as max_ingested_at
    from events
    group by
        action_country_iso3, date_added_day,
        event_code, actor1_code, actor2_code, action_geo_full_name

)

select
    country_iso3,
    event_day,
    -- cast: sum() of integers is HUGEINT in DuckDB
    cast(count(*) as bigint)                         as incidents,
    cast(sum(is_conflict) as bigint)                 as conflict_incidents,
    cast(sum(is_protest) as bigint)                  as protest_incidents,
    cast(sum(articles) as bigint)                    as articles,
    cast(sum(goldstein_x_articles) as double)        as goldstein_x_articles,
    cast(sum(tone_x_articles) as double)             as tone_x_articles,
    max(max_ingested_at)                             as max_ingested_at
from incidents
group by country_iso3, event_day
