{#-
    Clean schema names (staging, marts…) instead of dbt's default
    (<target_schema>_<custom_schema>). On Athena they are the Glue databases of the same
    names, created by Terraform.

    WORLDVISION_SCHEMA_PREFIX builds a separate copy, e.g. parity_staging, parity_marts:
    `make parity` uses it so the comparison never touches the real tables.
-#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- set prefix = env_var('WORLDVISION_SCHEMA_PREFIX', '') -%}
    {%- if custom_schema_name is none -%}
        {{ prefix ~ target.schema }}
    {%- else -%}
        {{ prefix ~ (custom_schema_name | trim) }}
    {%- endif -%}
{%- endmacro %}
