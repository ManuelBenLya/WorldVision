{#-
    The class an LLM gave each map story's headline (enrichment/headlines.py, ADR-0009).
    One row per story_key: the first class written. A story is classified once and its
    class is kept, because answers can vary between runs. Labels outside the five classes
    are dropped.
-#}

{%- set files = env_var('WORLDVISION_DATA_DIR', '') ~ '/lake/bronze/headline_classes/*/*.parquet' %}

with classes as (

    {%- if lake_files_exist(files) %}

    select
        story_key,
        label,
        model,
        "_ingested_at"                                  as classified_at
    from {{ source('enrichment', 'headline_classes') }}
    where story_key is not null
      {{ recent_headline_classes_filter() }}

    {%- else %}

    -- No classification has run on this lake yet.
    select
        cast(null as varchar)                           as story_key,
        cast(null as varchar)                           as label,
        cast(null as varchar)                           as model,
        cast(null as timestamp with time zone)          as classified_at
    where false

    {%- endif %}

),

-- A subquery instead of QUALIFY, which Athena does not support.
ranked as (

    select
        *,
        row_number() over (
            partition by story_key
            order by classified_at, label
        )                                               as class_rank
    from classes
    where label in ('conflict', 'protest', 'cooperation', 'talk', 'other')

)

select story_key, label, model, classified_at
from ranked
where class_rank = 1
