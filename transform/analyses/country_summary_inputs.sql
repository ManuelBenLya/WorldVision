{#-
    What the LLM read to summarize a country's week in the experiment of ADR-0013, which
    rejected the summaries: an analysis, compiled by validation/summaries and never built.

    The countries with the highest escalation on an index day (`summary_day`, else the
    latest), and for each the map stories of the index's 7 days that the LLM placed in
    it, in two parts:

    * `conflict_protest`: the stories typed conflict or protest, the kinds behind the
      index's conflict and protest pillars;
    * `other`: the rest of the country's news. Unclassified stories (GDELT's place, not
      the LLM's) and non-headlines are left out.

    The best stories of each part by importance, one row per headline: rank 1 is the
    story's own headline, the next ranks other headlines about the same event (ADR-0012),
    the most covered first.
-#}

with index_day as (

    select
        {%- if var('summary_day', '') %}
        date '{{ var("summary_day") }}'                                 as index_day
        {%- else %}
        max(date_day)                                                   as index_day
        from {{ ref('mart_country_instability') }}
        {%- endif %}

),

-- Subqueries ranked with row_number instead of QUALIFY, which Athena does not support.
scored as (

    select
        i.country_iso3,
        c.country_name,
        i.date_day                                                      as index_day,
        i.escalation_score,
        i.top_driver,
        row_number() over (
            order by i.escalation_score desc, i.country_iso3
        )                                                               as country_rank
    from {{ ref('mart_country_instability') }} as i
    join index_day as d
        on i.date_day = d.index_day
    join {{ ref('dim_country') }} as c
        on i.country_iso3 = c.country_iso3
    where i.escalation_score is not null

),

countries as (

    select *
    from scored
    where country_rank <= {{ var('summary_countries', 30) }}

),

stories as (

    select
        c.country_iso3,
        s.story_id,
        s.title,
        s.news_type,
        s.news_type_name,
        s.n_stories                                                     as n_headlines,
        s.importance,
        s.source_name,
        s.source_url,
        s.first_seen,
        case
            when s.news_type in ('conflict', 'protest') then 'conflict_protest'
            else 'other'
        end                                                             as part
    from {{ ref('mart_map_stories') }} as s
    join countries as c
        on s.country_iso3 = c.country_iso3
    where s.title is not null
      and s.news_type not in ('unclassified', 'no_headline')
      and s.last_seen >= cast(c.index_day as timestamp) - interval '6' day
      and s.first_seen < cast(c.index_day as timestamp) + interval '1' day

),

ranked_stories as (

    select
        *,
        row_number() over (
            partition by country_iso3, part
            order by importance desc, story_id
        )                                                               as story_rank
    from stories

),

chosen as (

    select *
    from ranked_stories
    where story_rank <= {{ var('summary_stories_per_part', 25) }}

),

other_headlines as (

    select
        h.story_id,
        h.title,
        row_number() over (
            partition by h.story_id
            order by h.n_outlets desc, h.first_seen, h.story_key
        ) + 1                                                           as headline_rank
    from {{ ref('mart_map_story_headlines') }} as h
    join chosen as s
        on h.story_id = s.story_id

),

headlines as (

    select story_id, title, 1 as headline_rank
    from chosen

    union all

    select story_id, title, headline_rank
    from other_headlines
    where headline_rank <= {{ var('summary_extra_headlines', 2) }} + 1

)

select
    c.country_iso3,
    c.country_name,
    c.index_day,
    c.escalation_score,
    c.top_driver,
    c.country_rank,
    s.part,
    s.story_rank,
    s.story_id,
    s.news_type_name,
    s.n_headlines,
    s.source_name,
    s.source_url,
    s.first_seen,
    h.headline_rank,
    h.title
from chosen as s
join countries as c
    on s.country_iso3 = c.country_iso3
join headlines as h
    on s.story_id = h.story_id
