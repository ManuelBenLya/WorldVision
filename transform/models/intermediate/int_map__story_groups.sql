{#-
    The map story each story of the window is drawn in (ADR-0012): map_key is the
    group_key of the group it joined, so stories about the same event share one point, or
    its own story_key when it has no group yet, when it starts its group, or with var
    group_stories: false.

    A title that is not a headline (an outlet's or a page's name, news type `no_headline`)
    stays apart, and so do the stories that joined a group it started: the map leaves
    those titles out and must not take real headlines with them.
-#}

with stories as (

    select distinct story_key
    from {{ ref('int_map__articles') }}

),

groups as (

    select story_key, group_key, similarity
    from {{ ref('stg_enrichment__story_groups') }}
    where {{ "true" if var('group_stories') else "false" }}

),

labels as (

    select story_key, news_type
    from {{ ref('stg_enrichment__headline_labels') }}

)

select
    s.story_key,
    case
        when g.group_key is null then s.story_key
        when coalesce(own.news_type, '') = 'no_headline' then s.story_key
        when coalesce(founder.news_type, '') = 'no_headline' then s.story_key
        else g.group_key
    end                                                 as map_key,
    g.similarity
from stories as s
left join groups as g
    on s.story_key = g.story_key
left join labels as own
    on s.story_key = own.story_key
left join labels as founder
    on g.group_key = founder.story_key
