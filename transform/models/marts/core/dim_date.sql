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
    {{ iso_day_of_week('date_day') }}               as iso_day_of_week,
    {{ iso_day_of_week('date_day') }} in (6, 7)     as is_weekend,
    cast(date_trunc('week', date_day) as date)  as week_start,
    cast(date_trunc('month', date_day) as date) as month_start
from spine
