{#-
    Place names as lookup keys (int_map__headline_places): what the LLM wrote for a
    headline's city or region against the gazetteer's names. Lowercase, a few letters that
    have no accent to strip spelled out (ł is not l plus a mark), accents stripped, and every
    run of characters other than a-z and 0-9 turned into one space: "Málaga" and "Malaga",
    "Łódź" and "Lodz", "Washington, D.C." and "Washington DC" get the same key. A name in
    another script gets an empty key and matches nothing.
-#}
{% macro place_key(column) -%}
    trim({{ regexp_replace_all(
        without_accents(
            "translate(replace(replace(replace(replace(lower(" ~ column ~ "), 'æ', 'ae'), 'œ', 'oe'), 'ß', 'ss'), 'þ', 'th'), 'łøđðıħ', 'loddih')"
        ),
        '[^a-z0-9]+',
        ' '
    ) }})
{%- endmacro %}


{#- Letters without their accents (é → e): Trino has no strip_accents, so it decomposes
    them (NFD) and drops the marks, which is what DuckDB's does. -#}
{% macro without_accents(column) -%}
    {{ return(adapter.dispatch('without_accents', 'worldvision')(column)) }}
{%- endmacro %}

{% macro default__without_accents(column) -%}
    strip_accents({{ column }})
{%- endmacro %}

{% macro athena__without_accents(column) -%}
    regexp_replace(normalize({{ column }}, NFD), '\p{M}', '')
{%- endmacro %}
