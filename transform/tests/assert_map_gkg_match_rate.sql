{#-
    Enrichment coverage: share of map window articles with a GKG headline. Below 80%,
    GKG slots are probably missing (or the URL format changed). Warning only.
-#}
{{ config(severity='warn') }}

select
    count(*)                                              as articles,
    count(*) filter (where has_gkg_match)                 as matched,
    round(count(*) filter (where has_gkg_match) / count(*), 3) as match_rate
from {{ ref('int_map__articles') }}
having count(*) filter (where has_gkg_match) / count(*) < 0.8
