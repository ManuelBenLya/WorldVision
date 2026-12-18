{#-
    The type and place an LLM gave each map story's headline (enrichment/headlines.py,
    ADR-0011). One row per story_key: the first label written. A story is labelled once and
    its label is kept, because answers can vary between runs. Types outside ref_news_types
    are dropped. The place is an ISO-3 code, `global` (the story happens nowhere in
    particular) or null (the headline does not say); a code that names no country becomes
    null. With a country, the city and the region the headline points to, as the model
    wrote them (int_map__headline_places finds them); null before the model was asked for
    them.
-#}

{%- set files = env_var('WORLDVISION_DATA_DIR', '') ~ '/lake/bronze/headline_labels/*/*.parquet' %}

with labels as (

    {%- if lake_files_exist(files) %}

    select
        story_key,
        news_type,
        upper(place)                                    as place,
        nullif(trim(city), '')                          as city,
        nullif(trim(region), '')                        as region,
        model,
        "_ingested_at"                                  as labelled_at
    from {{ source('enrichment', 'headline_labels') }}
    where story_key is not null
      {{ recent_enrichment_filter() }}

    {%- else %}

    -- No labelling has run on this lake yet.
    select
        cast(null as varchar)                           as story_key,
        cast(null as varchar)                           as news_type,
        cast(null as varchar)                           as place,
        cast(null as varchar)                           as city,
        cast(null as varchar)                           as region,
        cast(null as varchar)                           as model,
        cast(null as timestamp with time zone)          as labelled_at
    where false

    {%- endif %}

),

-- A subquery instead of QUALIFY, which Athena does not support.
ranked as (

    select
        l.story_key,
        l.news_type,
        c.country_iso3,
        coalesce(l.place = 'GLOBAL', false)             as is_global,
        case when c.country_iso3 is not null then l.city end    as city,
        case when c.country_iso3 is not null then l.region end  as region,
        l.model,
        l.labelled_at,
        row_number() over (
            partition by l.story_key
            order by l.labelled_at, l.news_type
        )                                               as label_rank
    from labels as l
    left join {{ ref('stg_reference__countries') }} as c
        on l.place = c.country_iso3
    where l.news_type in (
        select news_type from {{ ref('ref_news_types') }} where news_type <> 'unclassified'
    )

)

select story_key, news_type, country_iso3, is_global, city, region, model, labelled_at
from ranked
where label_rank = 1
