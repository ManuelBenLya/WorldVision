with spine as (

    {{ dbt_utils.date_spine(
        datepart="day",
        start_date="cast('2015-01-01' as date)",
        end_date="cast('2031-01-01' as date)"
    ) }}

)

select
    cast(date_day as date)                      as date_day,
    extract(year from date_day)                 as year,
    extract(quarter from date_day)              as quarter,
    extract(month from date_day)                as month,
    extract(week from date_day)                 as iso_week,
    extract(isodow from date_day)               as iso_day_of_week,
    extract(isodow from date_day) in (6, 7)     as is_weekend,
    date_trunc('week', date_day)::date          as week_start,
    date_trunc('month', date_day)::date         as month_start
from spine
