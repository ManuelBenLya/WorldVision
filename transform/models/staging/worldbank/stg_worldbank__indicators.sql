{#- Latest known value per indicator, country and year (the World Bank revises history). -#}

select
    indicator_id,
    country_iso3,
    try_cast(year as integer)        as year,
    try_cast(value as double)        as value,
    _ingested_at                     as ingested_at
from {{ source('worldbank', 'indicators') }}
qualify row_number() over (
    partition by indicator_id, country_iso3, year
    order by _ingested_at desc
) = 1
