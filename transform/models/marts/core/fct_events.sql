{#-
    Main fact: one deduplicated, enriched GDELT event.

    Incremental on _ingested_at (not on the event date) so that old slots loaded later by a
    backfill are picked up too. delete+insert on event_id keeps it idempotent when a slot
    is reprocessed.
-#}

{{
    config(
        materialized='incremental',
        unique_key='event_id',
        incremental_strategy='delete+insert',
        on_schema_change='append_new_columns',
    )
}}

with new_rows as (

    select *
    from {{ ref('stg_gdelt__events') }}
    where event_id is not null
    {% if is_incremental() %}
      and ingested_at > (
          select coalesce(max(ingested_at), '1970-01-01'::timestamptz)
                 - interval '{{ var("incremental_lookback_hours") }} hours'
          from {{ this }}
      )
    {% endif %}

),

deduplicated as (

    select *
    from new_rows
    qualify row_number() over (
        partition by event_id
        order by ingested_at desc, date_added desc
    ) = 1

),

fips as (

    select * from {{ ref('int_fips_to_iso3') }}

)

select
    e.event_id,
    e.event_date,
    e.date_added,
    cast(e.date_added as date)                                   as date_added_day,

    -- action
    e.event_code,
    e.event_base_code,
    e.event_root_code,
    e.quad_class,
    e.goldstein_scale,
    e.is_root_event,

    -- intensity / coverage
    e.num_mentions,
    e.num_sources,
    e.num_articles,
    e.avg_tone,

    -- actors
    e.actor1_code,
    e.actor1_name,
    e.actor1_country_code,
    e.actor1_type1_code,
    e.actor2_code,
    e.actor2_name,
    e.actor2_country_code,
    e.actor2_type1_code,

    -- where the action happens
    e.action_geo_type,
    e.action_geo_full_name,
    e.action_geo_country_fips,
    fips.country_iso3                                            as action_country_iso3,
    e.action_geo_adm1_code,
    e.action_geo_lat,
    e.action_geo_long,

    -- quality
    e.event_date < cast(e.date_added as date)
        - interval '{{ var("backdated_threshold_days") }} days'  as is_backdated,

    -- source and lineage
    e.source_url,
    e.source_domain,
    e.source_file,
    e.slot_ts,
    e.ingested_at

from deduplicated as e
left join fips
    on e.action_geo_country_fips = fips.fips_code
