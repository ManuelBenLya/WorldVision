{#-
    Pieces of the map's colour rules (ADR-0008, ADR-0009) shared by several models.
-#}

{#-
    The actor half of a map colour: the event is between political actors. That means two
    different countries, an international organisation and a country, or (violence and
    coercion only) an armed group on either side. A protest only needs a protester that
    is not a business. NULL country codes fail the <> test and fall through to the next
    condition.
-#}
{% macro political_actors(e) -%}
    case
        when {{ e }}.category_key = 'protest'
            then {{ e }}.actor1_code is not null and coalesce({{ e }}.actor1_type1_code, '') not in ('BUS', 'MNC')
        when {{ e }}.actor1_code is null or {{ e }}.actor2_code is null then false
        when {{ e }}.actor1_country_code <> {{ e }}.actor2_country_code then true
        when {{ e }}.actor1_code like 'IGO%'
            then {{ e }}.actor2_country_code is not null or {{ e }}.actor2_code like 'IGO%'
        when {{ e }}.actor2_code like 'IGO%' then {{ e }}.actor1_country_code is not null
        when {{ e }}.category_key in ('armed_violence', 'coercion')
            then {{ e }}.actor1_type1_code in ('MIL', 'REB', 'INS', 'SEP', 'UAF', 'RAD')
                or {{ e }}.actor2_type1_code in ('MIL', 'REB', 'INS', 'SEP', 'UAF', 'RAD')
        else false
    end
{%- endmacro %}

{#-
    The map colour of a CAMEO category, as the web app draws it (web/src/theme.ts).
    Statements and verbal tension have none: NULL.
-#}
{% macro colour_group(category_key) -%}
    case
        when {{ category_key }} in ('armed_violence', 'coercion', 'threats') then 'conflict'
        when {{ category_key }} = 'protest' then 'protest'
        when {{ category_key }} in ('diplomacy', 'material_cooperation', 'concessions') then 'cooperation'
    end
{%- endmacro %}

{#-
    Whether any local lake file matches a glob. A run of the pipeline that never classified
    a headline has none, and DuckDB's read_parquet fails on an empty glob. Athena reads an
    empty table instead, so it always answers true. When dbt parses the project, nothing is
    executed and the answer is true, so the model's source() is always recorded.
-#}
{% macro lake_files_exist(glob) -%}
    {{ return(adapter.dispatch('lake_files_exist', 'worldvision')(glob)) }}
{%- endmacro %}

{% macro default__lake_files_exist(glob) -%}
    {%- if not execute -%}
        {{ return(true) }}
    {%- endif -%}
    {%- set found = run_query("select count(*) from glob('" ~ glob ~ "')").rows[0][0] -%}
    {{ return(found > 0) }}
{%- endmacro %}

{% macro athena__lake_files_exist(glob) -%}
    {{ return(true) }}
{%- endmacro %}

{#-
    Athena: only what the enrichment wrote for the map window and a margin (the headline
    labels of ADR-0011, the story groups of ADR-0012), so the hourly runs read a bounded
    number of files. A story is labelled and grouped within hours of appearing, so older
    files belong to stories that left the map. DuckDB reads them all.
-#}
{% macro recent_enrichment_filter() -%}
    {{ return(adapter.dispatch('recent_enrichment_filter', 'worldvision')()) }}
{%- endmacro %}

{% macro default__recent_enrichment_filter() %}{% endmacro %}

{% macro athena__recent_enrichment_filter() -%}
    and slot_date >= current_date - interval '{{ var("map_window_days") + 2 }}' day
{%- endmacro %}
