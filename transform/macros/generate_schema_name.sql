{#-
    Clean schema names (staging, marts…) instead of dbt's default
    (<target_schema>_<custom_schema>). In phase 3 the Athena target will use Glue databases
    with the same names.
-#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
