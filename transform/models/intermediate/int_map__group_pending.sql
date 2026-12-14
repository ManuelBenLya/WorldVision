{#-
    Map stories to group with the stories about the same event (enrichment/story_groups.py,
    ADR-0012): every story with a headline and no group yet, with the time it first
    appeared. Empty when the map draws every story apart (var group_stories: false), so a
    rollback also stops the spending.
-#}

with articles as (

    select story_key, page_title, first_seen
    from {{ ref('int_map__articles') }}
    where page_title is not null

),

grouped as (

    select story_key
    from {{ ref('stg_enrichment__story_groups') }}

)

select
    a.story_key,
    max(a.page_title)                                   as title,
    min(a.first_seen)                                   as first_seen
from articles as a
left join grouped as g
    on a.story_key = g.story_key
where g.story_key is null
  and {{ "true" if var('group_stories') else "false" }}
group by a.story_key
