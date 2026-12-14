{#-
    The group of stories about the same event each map story joined
    (enrichment/story_groups.py, ADR-0012). One row per story_key: the first group written.
    A story is grouped once and keeps its group: its vector is compared with later stories
    only. The group_key is the story_key of the group's first story.
-#}

{%- set files = env_var('WORLDVISION_DATA_DIR', '') ~ '/lake/bronze/story_groups/*/*.parquet' %}

with groups as (

    {%- if lake_files_exist(files) %}

    select
        story_key,
        group_key,
        try_cast(similarity as double)                  as similarity,
        model,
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
        cast(null as double)                            as similarity,
        cast(null as varchar)                           as model,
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
        )                                               as group_rank
    from groups

)

select story_key, group_key, similarity, model, grouped_at
from ranked
where group_rank = 1
