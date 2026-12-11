{#-
    Everything the detail panel shows about a story, exported in 64 shards (the last
    column) so a click downloads one of them. It repeats the map fields: a link to a story
    can open the panel before its day of map points is loaded.
-#}
select
    story_id,
    title,
    image_url,
    source_url,
    source_name,
    n_outlets,
    num_sources,
    num_articles,
    importance,
    category_key,
    category_name,
    topic_name,
    event_code,
    event_description,
    root_description,
    tone,
    actor1_name,
    actor2_name,
    persons_raw,
    organizations_raw,
    location_name,
    country_iso3,
    geo_precision,
    lat,
    lon,
    first_seen,
    last_seen,
    {{ story_shard('story_id') }}  as shard
from {{ ref('mart_map_stories') }}
