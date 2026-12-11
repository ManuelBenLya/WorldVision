{#-
    The detail shard of a story (0-63), from the first two hex characters of its id, so
    the web app fetches about 1/64 of the story details on a click. The app computes the
    same number from the id (web/src/data/shard.ts): change both together. Plain SQL that
    DuckDB and Trino read alike; story ids are lowercase hex (dbt.hash).
-#}
{% macro story_shard(column) -%}
    (strpos('0123456789abcdef', substr({{ column }}, 1, 1)) - 1) * 4
        + (strpos('0123456789abcdef', substr({{ column }}, 2, 1)) - 1) % 4
{%- endmacro %}
