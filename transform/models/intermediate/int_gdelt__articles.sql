{#-
    One article per URL among the GKG slots of the map window, plus a day of margin: an
    article's GKG record comes in the same slot as the events extracted from it. A URL can
    show up in several slots when the article is updated: we keep the latest version.

    The window filter sits here, before the deduplication, because a filter on top of a
    window function cannot reach the bronze scan: Athena would read all of GKG every hour.
-#}

with articles as (

    select
        gkg_record_id,
        published_at,
        source_collection_id,
        source_name,
        document_url,
        page_title,
        image_url,
        tone,
        word_count,
        persons_raw,
        organizations_raw,
        source_language,
        source_file,
        slot_ts,
        slot_date,
        ingested_at,
        row_number() over (
            partition by document_url
            order by published_at desc, ingested_at desc, gkg_record_id desc
        ) as version_rank
    from {{ ref('stg_gdelt__gkg') }}
    where document_url is not null
      and slot_date >= cast({{ map_window_start() }} as date) - interval '1' day

)

-- A subquery instead of QUALIFY, which Athena does not support.
select
    gkg_record_id,
    published_at,
    source_collection_id,
    source_name,
    document_url,
    page_title,
    image_url,
    tone,
    word_count,
    persons_raw,
    organizations_raw,
    source_language,
    source_file,
    slot_ts,
    slot_date,
    ingested_at
from articles
where version_rank = 1
