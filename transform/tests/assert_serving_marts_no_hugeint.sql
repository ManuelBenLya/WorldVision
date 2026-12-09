{#-
    Marts exported to the serving layer must not contain HUGEINT/DECIMAL: pyarrow turns
    them into decimal128 and pandas into Decimal objects, which break float arithmetic in
    the app. Regression for a real dashboard failure. DuckDB and Athena both expose
    information_schema; Athena writes type names in lowercase.
-#}
-- depends_on: {{ ref('mart_map_stories') }}
-- depends_on: {{ ref('mart_map_story_events') }}
-- depends_on: {{ ref('agg_country_daily_events') }}
-- depends_on: {{ ref('dim_country') }}
-- depends_on: {{ ref('mart_country_instability') }}
select table_name, column_name, data_type
from information_schema.columns
where table_schema = '{{ generate_schema_name('marts', none) }}'
  and table_name in ('mart_map_stories', 'mart_map_story_events', 'agg_country_daily_events', 'dim_country', 'mart_country_instability')
  and (upper(data_type) like 'HUGEINT%' or upper(data_type) like 'DECIMAL%')
