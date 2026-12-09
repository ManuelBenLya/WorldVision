{#-
    Enrichment coverage: share of map window articles with a GKG headline. Below 80%,
    GKG slots are probably missing (or the URL format changed). Warning only.
-#}
{{ config(severity='warn') }}

-- cast: an integer division would truncate to 0 in Trino
select
    count(*)                                              as articles,
    count(*) filter (where has_gkg_match)                 as matched,
    round(cast(count(*) filter (where has_gkg_match) as double) / count(*), 3) as match_rate
from {{ ref('int_map__articles') }}
having cast(count(*) filter (where has_gkg_match) as double) / count(*) < 0.8
