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


{#-
    HTML entities in GKG headlines: the named ones, then every numeric one (&#x2013;,
    &#8211;), left in about one headline in ten until 2026-12 (data-quality #26).
    No-break spaces become spaces and zero-width characters go, so the headline's words
    are plain text. Named entities first: a double-encoded "&amp;#x2013;" decodes fully.
-#}
{% macro html_unescape(expr) -%}
    trim({{ html_plain_spaces(adapter.dispatch('html_unescape_numeric', 'worldvision')(
        html_unescape_named(expr))) }})
{%- endmacro %}

{% macro html_unescape_named(expr) -%}
    replace(replace(replace(replace(replace(
        {{ expr }},
        '&quot;', '"'), '&apos;', ''''), '&lt;', '<'), '&gt;', '>'), '&amp;', '&')
{%- endmacro %}

{#- Group 1 is a hex code point, group 2 a decimal one. -#}
{% macro html_numeric_entity() -%}
    '&#(?:[xX]([0-9A-Fa-f]{1,6})|([0-9]{1,7}));'
{%- endmacro %}

{#- The character of a code point, or '' when it is not a valid one (chr would fail). -#}
{% macro html_code_point_char(code_point) -%}
    case
        when {{ code_point }} between 1 and 1114111
            and {{ code_point }} not between 55296 and 57343
        then chr(cast({{ code_point }} as integer))
        else ''
    end
{%- endmacro %}

{#- DuckDB's regexp_replace takes no function: split the text around the entities and join
    the parts back with each entity decoded. One-element lists bind each value once. -#}
{% macro default__html_unescape_numeric(expr) -%}
    list_transform([{{ expr }}], lambda t:
        case
            when strpos(t, '&#') = 0 then t
            else list_transform([{
                'parts': regexp_split_to_array(t, {{ html_numeric_entity() }}),
                'hex': regexp_extract_all(t, {{ html_numeric_entity() }}, 1),
                'dec': regexp_extract_all(t, {{ html_numeric_entity() }}, 2)
            }], lambda e: array_to_string(list_transform(range(1, len(e.parts) + 1), lambda i:
                e.parts[i] || {{ html_code_point_char(
                    "coalesce(try_cast('0x' || e.hex[i] as bigint), try_cast(e.dec[i] as bigint))"
                ) }}), ''))[1]
        end)[1]
{%- endmacro %}

{#- Trino calls the function once per match, with the capturing groups. -#}
{% macro athena__html_unescape_numeric(expr) -%}
    regexp_replace({{ expr }}, {{ html_numeric_entity() }}, x -> {{ html_code_point_char(
        "coalesce(from_base(x[1], 16), cast(x[2] as bigint))") }})
{%- endmacro %}

{#- U+00A0 and U+202F are no-break spaces; U+200B-U+200D, U+2060 and U+FEFF have no width. -#}
{% macro html_plain_spaces(expr) -%}
    replace(replace(replace(replace(replace(replace(replace(
        {{ expr }},
        chr(160), ' '), chr(8239), ' '), chr(8203), ''), chr(8204), ''), chr(8205), ''),
        chr(8288), ''), chr(65279), '')
{%- endmacro %}
