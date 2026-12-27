{#-
    Distinct articles about physical violence (CAMEO roots 18-20) per country, over the
    index's latest 7 days. The index page lists a country as unusual only with enough of
    them, or with a known violence risk: the escalation score alone also rises with a few
    odd stories in a country with little news (docs/index-methodology.md).

    Articles, not incidents: one article can hold several events of the same fact.
-#}

with latest as (

    select max(date_day) as last_day from {{ ref('mart_country_instability') }}

)

select
    e.action_country_iso3                            as country_iso3,
    l.last_day                                       as date_day,
    cast(count(distinct e.source_url) as bigint)     as violence_articles_7d
from {{ ref('int_events__categorized') }} as e
cross join latest as l
where e.category_key = 'armed_violence'
  and not e.is_backdated
  and e.action_country_iso3 is not null
  and e.date_added_day <= l.last_day
  and e.date_added_day > {{ dbt.dateadd('day', -7, 'l.last_day') }}
  -- The same days as a constant, so Athena reads only recent partitions of fct_events. One
  -- day of margin: the index stops at the last complete day.
  and e.date_added_day >= cast({{ map_window_start() }} as date) - interval '1' day
group by e.action_country_iso3, l.last_day
