{#-
    Bronze holds one Parquet file per 15-minute slot. DuckDB reads them locally for free;
    Athena bills every byte and every S3 request, so its recurring runs filter on columns
    it can prune by (Phase 3, ADR-0006). default__ is DuckDB.

    Dates come from current_date or from a query at run time, never from Jinja at parse
    time: dbt caches parsed configs between runs (partial parsing), so a date computed
    there would go stale.
-#}

{#- UTC day of the row's slot, i.e. the date= folder of its file. -#}
{% macro bronze_slot_date() -%}
    {{ return(adapter.dispatch('bronze_slot_date', 'worldvision')()) }}
{%- endmacro %}

{% macro default__bronze_slot_date() -%}
    cast(timezone('UTC', "_slot_ts") as date)
{%- endmacro %}

{#- The partition column of the Glue table: filters on it skip whole folders. -#}
{% macro athena__bronze_slot_date() -%}
    slot_date
{%- endmacro %}


{#-
    Extra condition for incremental runs: `and <column> >= <bronze_lookback_days> ago`.
    Nothing on DuckDB, which keeps picking up backfills of any day. On Athena a backfill of
    older days needs a run with a wider window:
    --vars '{bronze_lookback_days: 30}'.
-#}
{% macro recent_partitions_filter(column) -%}
    {{ return(adapter.dispatch('recent_partitions_filter', 'worldvision')(column)) }}
{%- endmacro %}

{% macro default__recent_partitions_filter(column) %}{% endmacro %}

{% macro athena__recent_partitions_filter(column) -%}
    and {{ column }} >= current_date - interval '{{ var("bronze_lookback_days") }}' day
{%- endmacro %}


{#-
    incremental_predicates for an Iceberg merge: only look for matching rows among recent
    target rows, so a merge does not read the whole target. The new rows come from the
    last `bronze_lookback_days` of slots, and their earlier versions from the same slots;
    one more day is a margin.
-#}
{% macro recent_merge_predicates(column) -%}
    {{ return(adapter.dispatch('recent_merge_predicates', 'worldvision')(column)) }}
{%- endmacro %}

{% macro default__recent_merge_predicates(column) -%}
    {{ return(none) }}
{%- endmacro %}

{% macro athena__recent_merge_predicates(column) -%}
    {%- set days = var('bronze_lookback_days') + 1 -%}
    {{ return([
        "(target." ~ column ~ " >= current_date - interval '" ~ days ~ "' day"
        ~ " or target." ~ column ~ " is null)"
    ]) }}
{%- endmacro %}


{#- Start of the map window: `map_window_days` before the latest event, not before now. -#}
{% macro map_window_start() -%}
    {{ return(adapter.dispatch('map_window_start', 'worldvision')()) }}
{%- endmacro %}

{% macro default__map_window_start() -%}
    (select max(date_added) from {{ ref('fct_events') }}) - interval '{{ var("map_window_days") }}' day
{%- endmacro %}

{#-
    Athena: the latest event is looked up first and written as a literal. Iceberg can only
    skip the files outside the window when the bound is a constant; with the subquery
    every hourly map build would read all of fct_events. The lookup itself reads the last
    two days' partitions first, and the whole column only if they are empty.
-#}
{% macro athena__map_window_start() -%}
    {%- set latest = none -%}
    {%- if execute -%}
        {%- set lookup = 'select max(date_added) from ' ~ ref('fct_events') -%}
        {%- set latest = run_query(lookup ~ " where date_added_day >= current_date - interval '2' day").rows[0][0] -%}
        {%- if latest is none -%}
            {%- set latest = run_query(lookup).rows[0][0] -%}
        {%- endif -%}
    {%- endif -%}
    {%- if latest is none -%}
        (select max(date_added) from {{ ref('fct_events') }})
    {%- else -%}
        timestamp '{{ latest }}'
    {%- endif %} - interval '{{ var("map_window_days") }}' day
{%- endmacro %}
