{#-
    The CAMEO events behind each story, for the detail panel, in the same 64 shards as
    srv_story_details. The article URL of each event is left out: it is most of the
    volume and the panel links the story's own source.
-#}
select
    story_id,
    event_id,
    date_added,
    event_code,
    event_description,
    category_name,
    quad_class,
    goldstein_scale,
    actor1_name,
    actor2_name,
    location_name,
    num_sources,
    num_articles,
    avg_tone,
    {{ story_shard('story_id') }}  as shard
from {{ ref('mart_map_story_events') }}
