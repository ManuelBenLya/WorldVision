{#-
    Engine-specific parsing helpers, via adapter.dispatch.
    Only DuckDB (default__) for now. Phase 3 adds bigquery__ implementations
    without touching the models.
-#}

{% macro parse_yyyymmdd(column) -%}
    {{ return(adapter.dispatch('parse_yyyymmdd', 'worldvision')(column)) }}
{%- endmacro %}

{% macro default__parse_yyyymmdd(column) -%}
    cast(try_strptime({{ column }}, '%Y%m%d') as date)
{%- endmacro %}


{% macro parse_yyyymmddhhmmss(column) -%}
    {{ return(adapter.dispatch('parse_yyyymmddhhmmss', 'worldvision')(column)) }}
{%- endmacro %}

{% macro default__parse_yyyymmddhhmmss(column) -%}
    try_strptime({{ column }}, '%Y%m%d%H%M%S')
{%- endmacro %}


{% macro url_domain(column) -%}
    {{ return(adapter.dispatch('url_domain', 'worldvision')(column)) }}
{%- endmacro %}

{% macro default__url_domain(column) -%}
    nullif(regexp_extract(lower({{ column }}), '^https?://(?:www\.)?([^/:?#]+)', 1), '')
{%- endmacro %}


{% macro extract_xml_tag(column, tag) -%}
    {{ return(adapter.dispatch('extract_xml_tag', 'worldvision')(column, tag)) }}
{%- endmacro %}

{% macro default__extract_xml_tag(column, tag) -%}
    nullif(trim(regexp_extract({{ column }}, '<{{ tag }}>(.*?)</{{ tag }}>', 1)), '')
{%- endmacro %}


{#- Most common HTML entities in GKG headlines. Standard SQL (replace): portable. -#}
{% macro html_unescape(expr) -%}
    replace(replace(replace(replace(replace(replace(replace(
        {{ expr }},
        '&quot;', '"'), '&#39;', ''''), '&#039;', ''''), '&apos;', ''''),
        '&lt;', '<'), '&gt;', '>'), '&amp;', '&')
{%- endmacro %}
