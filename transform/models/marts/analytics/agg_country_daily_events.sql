{#-
    Daily activity per country and category. Base for the dashboard and, in phase 2,
    for the instability index.

    Quality filters:
      * "backdated" events are excluded (is_backdated)
      * events without an ISO-3 resolvable action country are excluded
    The day is the publication day (date_added_day): it reflects current affairs and does
    not depend on the sometimes wrong SQLDATE coding.
-#}

with events as (

    select *
    from {{ ref('int_events__categorized') }}
    where not is_backdated
      and action_country_iso3 is not null

)

select
    action_country_iso3                                                     as country_iso3,
    date_added_day                                                          as event_day,

    count(*)                                                                as total_events,
    -- sum() of integers in DuckDB returns HUGEINT (128 bits): pandas gets Decimal.
    cast(sum(num_articles) as bigint)                                       as total_articles,
    count(*) filter (where category_key = 'protest')                        as protest_events,
    count(*) filter (where category_key = 'armed_violence')                 as armed_violence_events,
    count(*) filter (where category_key = 'coercion')                       as coercion_events,
    count(*) filter (where category_key = 'threats')                        as threat_events,
    count(*) filter (where category_key = 'diplomacy')                      as diplomacy_events,
    count(*) filter (where category_key = 'material_cooperation')           as cooperation_events,
    count(*) filter (where event_code = '057')                              as formal_agreement_events,
    count(*) filter (where quad_class in (3, 4))                            as conflict_events,
    round(count(*) filter (where quad_class in (3, 4)) / count(*), 4)       as conflict_share,

    -- averages weighted by article count (widely covered events weigh more)
    round(sum(avg_tone * num_articles) / nullif(sum(num_articles), 0), 3)        as weighted_avg_tone,
    round(sum(goldstein_scale * num_articles) / nullif(sum(num_articles), 0), 3) as weighted_avg_goldstein

from events
group by 1, 2
