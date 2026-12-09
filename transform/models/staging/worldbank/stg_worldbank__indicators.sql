{#- Latest known value per indicator, country and year (the World Bank revises history). -#}

with ranked as (

    select
        indicator_id,
        country_iso3,
        try_cast(year as integer)        as year,
        try_cast(value as double)        as value,
        "_ingested_at"                   as ingested_at,
        row_number() over (
            partition by indicator_id, country_iso3, year
            order by "_ingested_at" desc
        )                                as snapshot_rank
    from {{ source('worldbank', 'indicators') }}

)

-- A subquery instead of QUALIFY, which Athena does not support.
select indicator_id, country_iso3, year, value, ingested_at
from ranked
where snapshot_rank = 1
