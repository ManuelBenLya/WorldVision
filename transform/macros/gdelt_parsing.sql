{#-
    Engine-specific parsing helpers, via adapter.dispatch: default__ is DuckDB (local and
    CI), athena__ is Athena/Trino (Phase 3, ADR-0006). The URL, XML and HTML helpers are
    written in SQL that both engines read the same way.
-#}

{% macro parse_yyyymmdd(column) -%}
    {{ return(adapter.dispatch('parse_yyyymmdd', 'worldvision')(column)) }}
{%- endmacro %}

{% macro default__parse_yyyymmdd(column) -%}
    cast(try_strptime({{ column }}, '%Y%m%d') as date)
{%- endmacro %}

{% macro athena__parse_yyyymmdd(column) -%}
    cast(try(date_parse({{ column }}, '%Y%m%d')) as date)
{%- endmacro %}


{% macro parse_yyyymmddhhmmss(column) -%}
    {{ return(adapter.dispatch('parse_yyyymmddhhmmss', 'worldvision')(column)) }}
{%- endmacro %}

{% macro default__parse_yyyymmddhhmmss(column) -%}
    try_strptime({{ column }}, '%Y%m%d%H%M%S')
{%- endmacro %}

{#- Trino's date_parse takes MySQL format specifiers: %i is minutes, %s seconds. -#}
{% macro athena__parse_yyyymmddhhmmss(column) -%}
    try(date_parse({{ column }}, '%Y%m%d%H%i%s'))
{%- endmacro %}


{#- regexp_extract returns '' without a match in DuckDB and NULL in Trino: nullif evens it out. -#}
{% macro url_domain(column) -%}
    nullif(regexp_extract(lower({{ column }}), '^https?://(?:www\.)?([^/:?#]+)', 1), '')
{%- endmacro %}


{% macro extract_xml_tag(column, tag) -%}
    nullif(trim(regexp_extract({{ column }}, '<{{ tag }}>(.*?)</{{ tag }}>', 1)), '')
{%- endmacro %}


{#- Most common HTML entities in GKG headlines. -#}
{% macro html_unescape(expr) -%}
    replace(replace(replace(replace(replace(replace(replace(
        {{ expr }},
        '&quot;', '"'), '&#39;', ''''), '&#039;', ''''), '&apos;', ''''),
        '&lt;', '<'), '&gt;', '>'), '&amp;', '&')
{%- endmacro %}
