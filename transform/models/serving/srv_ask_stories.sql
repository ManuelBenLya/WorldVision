{#-
    The stories the news chat answers from (ask/, ADR-0014): one row per titled map story
    of the window, with up to three of its other headlines and the Titan vector of the
    headline that names it. Not public: the export writes it to the lake's private ask/
    prefix, which the chat's function reads, not to serving/.
-#}

with others as (

    select
        story_id,
        array_agg(title order by headline_rank)                 as other_titles
    from (
        -- A subquery instead of QUALIFY, which Athena does not support.
        select
            story_id,
            title,
            row_number() over (
                partition by story_id
                order by n_outlets desc, first_seen, story_key
            )                                                   as headline_rank
        from {{ ref('mart_map_story_headlines') }}
    ) as ranked
    where headline_rank <= 3
    group by story_id

)

select
    s.story_id,
    s.title,
    o.other_titles,
    s.source_name,
    s.source_url,
    s.n_stories,
    s.importance,
    s.news_type,
    s.news_type_name,
    s.geo_source,
    s.country_iso3,
    s.country_name,
    c.continent_name,
    s.location_name,
    s.lat,
    s.lon,
    s.first_seen,
    s.last_seen,
    g.embedding
from {{ ref('mart_map_stories') }} as s
left join others as o
    on s.story_id = o.story_id
left join {{ ref('stg_enrichment__story_vectors') }} as g
    on s.lead_story_key = g.story_key
left join {{ ref('dim_country') }} as c
    on s.country_iso3 = c.country_iso3
where s.has_title
  and s.news_type <> 'no_headline'
