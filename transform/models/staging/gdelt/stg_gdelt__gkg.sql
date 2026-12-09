{#-
    GKG staging: one news article per row, with headline, image and tone.
-#}

with source as (

    select * from {{ source('gdelt', 'gkg') }}

),

renamed as (

    select
        GKGRECORDID                                                         as gkg_record_id,
        {{ parse_yyyymmddhhmmss('"DATE"') }}                                as published_at,
        try_cast(SourceCollectionIdentifier as integer)                     as source_collection_id,
        lower(SourceCommonName)                                             as source_name,
        DocumentIdentifier                                                  as document_url,

        {{ html_unescape(extract_xml_tag('Extras', 'PAGE_TITLE')) }}        as page_title,
        case when SharingImage like 'http%' then SharingImage end           as image_url,

        -- V2Tone: "tone,positive,negative,polarity,activity_density,self_density,word_count"
        try_cast({{ dbt.split_part('V2Tone', "','", 1) }} as double)        as tone,
        try_cast({{ dbt.split_part('V2Tone', "','", 7) }} as integer)       as word_count,

        Persons                                                             as persons_raw,
        Organizations                                                       as organizations_raw,

        -- The main feed is English only; the translated one carries "srclc:<lang>;…"
        coalesce(nullif(regexp_extract(TranslationInfo, 'srclc:([a-z]+)', 1), ''), 'eng')
                                                                            as source_language,

        -- lineage (quoted: Athena rejects unquoted names starting with "_")
        "_source_file"                                                      as source_file,
        "_slot_ts"                                                          as slot_ts,
        {{ bronze_slot_date() }}                                            as slot_date,
        "_ingested_at"                                                      as ingested_at

    from source

)

select * from renamed
