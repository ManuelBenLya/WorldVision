{#-
    Detail for the map panel: the CAMEO events extracted from each map story, across all
    its syndicated articles and the stories about the same event drawn with it (map_key,
    ADR-0012). Built after the story groups, in the second pass of the hourly run.
-#}

with articles as (

    select a.source_url, substr({{ dbt.hash('g.map_key') }}, 1, 16) as story_id
    from {{ ref('int_map__articles') }} as a
    join {{ ref('int_map__story_groups') }} as g
        on a.story_key = g.story_key

)

select
    a.story_id,
    e.event_id,
    e.date_added,
    e.event_code,
    e.event_description,
    e.category_name,
    e.quad_class,
    e.goldstein_scale,
    e.actor1_name,
    e.actor2_name,
    e.action_geo_full_name                                    as location_name,
    e.num_sources,
    e.num_articles,
    e.avg_tone,
    e.source_url
from articles as a
join {{ ref('int_events__categorized') }} as e
    on e.source_url = a.source_url
where not e.is_backdated
  and e.date_added > {{ map_window_start() }}
