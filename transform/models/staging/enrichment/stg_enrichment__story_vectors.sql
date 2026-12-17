{#-
    The vector of each grouped story's headline (enrichment/story_groups.py, ADR-0012),
    which the news chat searches (srv_ask_stories, ADR-0014). One row per story_key, from
    the row stg_enrichment__story_groups keeps (the first written). A model of its own so
    the unit tests that mock that one need no array column: Athena cannot cast a fixture
    to one.
-#}

{%- set files = env_var('WORLDVISION_DATA_DIR', '') ~ '/lake/bronze/story_groups/*/*.parquet' %}

with vectors as (

    {%- if lake_files_exist(files) %}

    select
        story_key,
        group_key,
        embedding,
        "_ingested_at"                                  as grouped_at
    from {{ source('enrichment', 'story_groups') }}
    where story_key is not null
      and group_key is not null
      {{ recent_enrichment_filter() }}

    {%- else %}

    -- No grouping has run on this lake yet.
    select
        cast(null as varchar)                           as story_key,
        cast(null as varchar)                           as group_key,
        cast(null as float[])                           as embedding,
        cast(null as timestamp with time zone)          as grouped_at
    where false

    {%- endif %}

),

-- A subquery instead of QUALIFY, which Athena does not support.
ranked as (

    select
        *,
        row_number() over (
            partition by story_key
            order by grouped_at, group_key
        )                                               as vector_rank
    from vectors

)

select story_key, embedding
from ranked
where vector_rank = 1
