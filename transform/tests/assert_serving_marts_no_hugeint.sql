{#-
    Relations exported to the serving layer (serving/contract.py) must not contain
    HUGEINT/DECIMAL: DuckDB's sum() of integers is HUGEINT, which Parquet stores as a
    decimal, while Athena returns bigint, so the two exports would hand the web app
    different types. Cast sums to bigint. Regression for a real dashboard failure.
    DuckDB and Athena both expose information_schema; Athena writes type names in lowercase.
-#}
-- depends_on: {{ ref('srv_country_daily_news') }}
-- depends_on: {{ ref('dim_country') }}
-- depends_on: {{ ref('mart_country_instability') }}
-- depends_on: {{ ref('mart_country_violence_risk') }}
-- depends_on: {{ ref('mart_country_violence_articles') }}
-- depends_on: {{ ref('srv_map_points') }}
-- depends_on: {{ ref('srv_story_details') }}
-- depends_on: {{ ref('srv_story_events') }}
-- depends_on: {{ ref('srv_country_top_stories') }}
select table_name, column_name, data_type
from information_schema.columns
where table_schema = '{{ generate_schema_name('marts', none) }}'
  and table_name in ('srv_country_daily_news', 'dim_country', 'mart_country_instability',
                     'mart_country_violence_risk', 'mart_country_violence_articles',
                     'srv_map_points', 'srv_story_details', 'srv_story_events', 'srv_country_top_stories')
  and (upper(data_type) like 'HUGEINT%' or upper(data_type) like 'DECIMAL%')
