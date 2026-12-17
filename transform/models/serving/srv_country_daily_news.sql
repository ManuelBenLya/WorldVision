{#-
    The dashboard's data: stories and headlines per country, day and news type, since the
    news types exist (agg_country_daily_news). Global stories have no country.
-#}
select
    news_day,
    country_iso3,
    news_type,
    news_type_name,
    stories,
    headlines
from {{ ref('agg_country_daily_news') }}
