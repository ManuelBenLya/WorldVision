{#-
    The other headlines of each map story that stands for several (ADR-0012): every story
    grouped into it but the one whose headline names the point. One row per story, with
    its most covered article, for the panel's list of related headlines.
-#}

with points as (

    select story_id, lead_story_key
    from {{ ref('mart_map_stories') }}
    where n_stories > 1

),

articles as (

    select a.*, substr({{ dbt.hash('g.map_key') }}, 1, 16) as story_id
    from {{ ref('int_map__articles') }} as a
    join {{ ref('int_map__story_groups') }} as g
        on a.story_key = g.story_key
    where a.page_title is not null

),

-- Trino has no DISTINCT in window functions.
coverage as (

    select story_key, count(distinct source_name) as n_outlets
    from articles
    group by story_key

),

-- A subquery instead of QUALIFY, which Athena does not support.
ranked as (

    select
        *,
        row_number() over (
            partition by story_key
            order by max_num_sources desc, max_num_articles desc, first_seen, source_url
        ) as article_rank
    from articles

)

select
    r.story_id,
    r.story_key,
    r.page_title                                                        as title,
    r.source_url,
    r.source_name,
    c.n_outlets,
    r.first_seen
from ranked as r
join points as p
    on r.story_id = p.story_id
    and r.story_key <> p.lead_story_key
join coverage as c
    on r.story_key = c.story_key
where r.article_rank = 1
