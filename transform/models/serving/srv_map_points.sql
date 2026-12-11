{#-
    The map layer of the web app: what it needs to draw, filter and label every story.
    Exported in one folder per day of last_seen (the last column), so the default 24-hour
    window downloads one or two days instead of the whole map window. The detail panel
    reads srv_story_details.
-#}
select
    story_id,
    title,
    source_name,
    n_outlets,
    importance,
    category_key,
    category_name,
    topic_name,
    location_name,
    country_iso3,
    geo_precision,
    lat,
    lon,
    last_seen,
    {{ story_shard('story_id') }}             as shard,
    cast(cast(last_seen as date) as varchar)  as day
from {{ ref('mart_map_stories') }}
