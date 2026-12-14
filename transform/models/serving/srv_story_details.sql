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
    n_stories,
    num_sources,
    num_articles,
    importance,
    news_type,
    news_type_name,
    map_colour,
    topic_name,
    colour_source,
    category_name,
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
    geo_source,
    lat,
    lon,
    first_seen,
    last_seen,
    {{ story_shard('story_id') }}  as shard
from {{ ref('mart_map_stories') }}
where news_type <> 'no_headline'
