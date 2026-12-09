{#-
    SQL that DuckDB and Athena/Trino spell differently (Phase 3, ADR-0006). default__ is
    DuckDB. Differences that only change results, not syntax, are handled in the models
    themselves, next to a comment: integer division truncates in Trino, greatest() and
    least() return NULL there when any argument is NULL, round() of a double halfway
    between two decimals can go either way (marts leave rounding to the app), and joins
    with USING do not allow qualified references to the join column.
-#}

{#- ISO day of week: 1 = Monday … 7 = Sunday. -#}
{% macro iso_day_of_week(column) -%}
    {{ return(adapter.dispatch('iso_day_of_week', 'worldvision')(column)) }}
{%- endmacro %}

{% macro default__iso_day_of_week(column) -%}
    isodow({{ column }})
{%- endmacro %}

{% macro athena__iso_day_of_week(column) -%}
    day_of_week({{ column }})
{%- endmacro %}


{#- Replace every match: without the 'g' flag DuckDB replaces only the first one. -#}
{% macro regexp_replace_all(column, pattern, replacement) -%}
    {{ return(adapter.dispatch('regexp_replace_all', 'worldvision')(column, pattern, replacement)) }}
{%- endmacro %}

{% macro default__regexp_replace_all(column, pattern, replacement) -%}
    regexp_replace({{ column }}, '{{ pattern }}', '{{ replacement }}', 'g')
{%- endmacro %}

{% macro athena__regexp_replace_all(column, pattern, replacement) -%}
    regexp_replace({{ column }}, '{{ pattern }}', '{{ replacement }}')
{%- endmacro %}


{#- Aggregate: the first `n` distinct values in alphabetical order, joined by `separator`. -#}
{% macro distinct_sample(column, n, separator) -%}
    {{ return(adapter.dispatch('distinct_sample', 'worldvision')(column, n, separator)) }}
{%- endmacro %}

{% macro default__distinct_sample(column, n, separator) -%}
    array_to_string(list_slice(list(distinct {{ column }} order by {{ column }}), 1, {{ n }}), '{{ separator }}')
{%- endmacro %}

{% macro athena__distinct_sample(column, n, separator) -%}
    array_join(slice(array_sort(array_distinct(array_agg({{ column }}))), 1, {{ n }}), '{{ separator }}')
{%- endmacro %}


{#- Incremental strategy that replaces rows by unique_key. Athena can only merge, and only
    into Iceberg tables; DuckDB keeps delete+insert. Both give the same rows. -#}
{% macro upsert_strategy() -%}
    {{ return(adapter.dispatch('upsert_strategy', 'worldvision')()) }}
{%- endmacro %}

{% macro default__upsert_strategy() -%}
    {{ return('delete+insert') }}
{%- endmacro %}

{% macro athena__upsert_strategy() -%}
    {{ return('merge') }}
{%- endmacro %}
