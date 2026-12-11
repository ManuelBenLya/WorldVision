{#-
    The three most covered stories behind each scored country's latest index value: of
    the kind that drives its escalation (conflict or protests), or of any kind when the
    driver is sentiment. The map window already limits them to the last week.
-#}
with latest as (

    select country_iso3, top_driver
    from {{ ref('mart_country_instability') }}
    where date_day = (select max(date_day) from {{ ref('mart_country_instability') }})
      and escalation_score is not null

),

ranked as (

    select
        s.country_iso3,
        l.top_driver,
        s.story_id,
        s.title,
        s.source_name,
        s.source_url,
        s.category_key,
        s.importance,
        row_number() over (
            partition by s.country_iso3
            order by s.importance desc, s.story_id
        ) as story_rank
    from {{ ref('mart_map_stories') }} as s
    join latest as l
        on s.country_iso3 = l.country_iso3
    where (l.top_driver = 'conflict' and s.category_key in ('armed_violence', 'coercion'))
       or (l.top_driver = 'protest' and s.category_key = 'protest')
       or l.top_driver = 'sentiment'
       or l.top_driver is null

)

select
    country_iso3,
    story_rank,
    top_driver,
    story_id,
    title,
    source_name,
    source_url,
    category_key,
    importance
from ranked
where story_rank <= 3
