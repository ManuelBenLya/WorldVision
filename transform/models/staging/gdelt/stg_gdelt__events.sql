{#-
    GDELT Events staging: snake_case renaming and safe typing (try_cast).
    No filtering or deduplication: that happens in fct_events, incrementally.
-#}

{%- set actor_fields = [
    ('Code', 'code'), ('Name', 'name'), ('CountryCode', 'country_code'),
    ('KnownGroupCode', 'known_group_code'), ('EthnicCode', 'ethnic_code'),
    ('Religion1Code', 'religion1_code'), ('Religion2Code', 'religion2_code'),
    ('Type1Code', 'type1_code'), ('Type2Code', 'type2_code'), ('Type3Code', 'type3_code'),
] -%}

{%- set geo_prefixes = [('Actor1Geo', 'actor1_geo'), ('Actor2Geo', 'actor2_geo'), ('ActionGeo', 'action_geo')] -%}

with source as (

    select * from {{ source('gdelt', 'events') }}

),

renamed as (

    select
        -- identifiers and dates
        try_cast(GLOBALEVENTID as bigint)                     as event_id,
        {{ parse_yyyymmdd('SQLDATE') }}                       as event_date,
        {{ parse_yyyymmddhhmmss('DATEADDED') }}               as date_added,

        -- actors
        {%- for actor in ['Actor1', 'Actor2'] %}
        {%- for src, dst in actor_fields %}
        {{ actor }}{{ src }} as {{ actor | lower }}_{{ dst }},
        {%- endfor %}
        {%- endfor %}

        -- action (CAMEO)
        try_cast(IsRootEvent as integer) = 1                  as is_root_event,
        EventCode                                             as event_code,
        EventBaseCode                                         as event_base_code,
        EventRootCode                                         as event_root_code,
        try_cast(QuadClass as integer)                        as quad_class,
        try_cast(GoldsteinScale as double)                    as goldstein_scale,
        try_cast(NumMentions as integer)                      as num_mentions,
        try_cast(NumSources as integer)                       as num_sources,
        try_cast(NumArticles as integer)                      as num_articles,
        try_cast(AvgTone as double)                           as avg_tone,

        -- geography (country codes are FIPS 10-4, not ISO)
        {%- for src, dst in geo_prefixes %}
        try_cast({{ src }}_Type as integer)                   as {{ dst }}_type,
        {{ src }}_FullName                                    as {{ dst }}_full_name,
        {{ src }}_CountryCode                                 as {{ dst }}_country_fips,
        {{ src }}_ADM1Code                                    as {{ dst }}_adm1_code,
        {{ src }}_ADM2Code                                    as {{ dst }}_adm2_code,
        try_cast({{ src }}_Lat as double)                     as {{ dst }}_lat,
        try_cast({{ src }}_Long as double)                    as {{ dst }}_long,
        {{ src }}_FeatureID                                   as {{ dst }}_feature_id,
        {%- endfor %}

        -- source
        SOURCEURL                                             as source_url,
        {{ url_domain('SOURCEURL') }}                         as source_domain,

        -- lineage (quoted: Athena rejects unquoted names starting with "_")
        "_source_file"                                        as source_file,
        "_slot_ts"                                            as slot_ts,
        {{ bronze_slot_date() }}                              as slot_date,
        "_ingested_at"                                        as ingested_at

    from source

)

select * from renamed
