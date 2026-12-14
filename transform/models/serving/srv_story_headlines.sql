{#-
    The other headlines of the map stories that stand for several (ADR-0012), for the
    detail panel, in the same 64 shards as srv_story_details.
-#}
select
    story_id,
    title,
    source_url,
    source_name,
    n_outlets,
    first_seen,
    {{ story_shard('story_id') }}  as shard
from {{ ref('mart_map_story_headlines') }}
