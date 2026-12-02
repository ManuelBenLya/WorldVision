{#-
    One article per URL. A URL can show up in several GKG slots when the article is
    updated: we keep the latest version.
-#}

select *
from {{ ref('stg_gdelt__gkg') }}
where document_url is not null
qualify row_number() over (
    partition by document_url
    order by published_at desc, ingested_at desc
) = 1
