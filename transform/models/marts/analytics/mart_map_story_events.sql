{#-
    Detail for the map panel: the CAMEO events extracted from each story
    (across all its syndicated articles).
-#}

with articles as (

    select source_url, left(md5(story_key), 16) as story_id
    from {{ ref('int_map__articles') }}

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
  and e.date_added > (select max(date_added) from {{ ref('fct_events') }})
                     - interval '{{ var("map_window_days") }} days'
