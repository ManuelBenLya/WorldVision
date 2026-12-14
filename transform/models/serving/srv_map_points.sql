{#-
    The map layer of the web app: what it needs to draw, filter and label every story.
    Exported in one folder per day of last_seen (the last column), so the default 24-hour
    window downloads one or two days instead of the whole map window. The detail panel
    reads srv_story_details. A title that is not a headline (an outlet's or a page's name)
    names no story, so it is left out; a global story has no point (lat and lon null) and is
    only listed.
-#}
select
    story_id,
    title,
    source_name,
    n_outlets,
    n_stories,
    importance,
    news_type,
    news_type_name,
    map_colour,
    topic_name,
    location_name,
    country_iso3,
    geo_precision,
    geo_source,
    lat,
    lon,
    last_seen,
    {{ story_shard('story_id') }}             as shard,
    cast(cast(last_seen as date) as varchar)  as day
from {{ ref('mart_map_stories') }}
where news_type <> 'no_headline'
