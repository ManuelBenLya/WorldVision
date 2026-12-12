{#-
    Headlines still carrying an HTML entity after html_unescape. Above 0.5% of the map
    window's titled articles, GKG headlines use an encoding the macro does not decode
    (data-quality #26). Warning only.
-#}
{{ config(severity='warn') }}

-- cast: an integer division would truncate to 0 in Trino
select
    count(*)                                              as titled,
    count(*) filter (where page_title like '%&#%;%')      as with_entity
from {{ ref('int_map__articles') }}
where page_title is not null
having cast(count(*) filter (where page_title like '%&#%;%') as double) / count(*) > 0.005
