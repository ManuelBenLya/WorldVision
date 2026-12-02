{#-
    One row = one map point = one story (syndicated articles grouped).

    Importance: ln(1+sources) + ln(1+articles) + ln(1+outlets publishing it).
    Logarithmic so a few huge stories don't flatten the scale.
    The representative article is the one with an image and the most coverage.
-#}

with articles as (

    select * from {{ ref('int_map__articles') }}

),

story_stats as (

    select
        story_key,
        count(*)                                                        as n_articles,
        count(distinct source_name)                                     as n_outlets,
        array_to_string(list_slice(list(distinct source_name order by source_name), 1, 6), ', ')
                                                                        as outlets_sample,
        cast(sum(n_events) as bigint)                                   as n_events,
        max(max_num_sources)                                            as num_sources,
        max(max_num_articles)                                           as num_articles,
        min(first_seen)                                                 as first_seen,
        max(first_seen)                                                 as last_seen
    from articles
    group by 1

),

representative as (

    select *
    from articles
    qualify row_number() over (
        partition by story_key
        order by (image_url is not null) desc, max_num_sources desc, max_num_articles desc,
                 first_seen, source_url
    ) = 1

)

select
    left(md5(r.story_key), 16)                                          as story_id,
    coalesce(
        r.page_title,
        r.event_description || ' · ' || coalesce(r.action_geo_full_name, 'unknown location')
    )                                                                   as title,
    r.page_title is not null                                            as has_title,
    r.image_url,
    r.source_url,
    r.source_name,
    s.outlets_sample,
    s.n_outlets,
    s.n_articles,
    s.n_events,
    s.num_sources,
    s.num_articles,
    round(ln(1 + s.num_sources) + ln(1 + s.num_articles) + ln(1 + s.n_outlets), 3)
                                                                        as importance,

    r.category_key,
    r.category_name,
    r.event_code,
    r.event_description,
    r.root_description,
    r.quad_class,
    r.goldstein_scale,
    coalesce(r.article_tone, r.event_avg_tone)                          as tone,
    r.actor1_name,
    r.actor2_name,
    r.persons_raw,
    r.organizations_raw,
    r.source_language,

    r.action_geo_full_name                                              as location_name,
    r.action_country_iso3                                               as country_iso3,
    c.country_name,
    case
        when r.action_geo_type = 1 then 'country'
        when r.action_geo_type in (2, 5) then 'region'
        when r.action_geo_type in (3, 4) then 'city'
    end                                                                 as geo_precision,
    r.action_geo_lat                                                    as lat,
    r.action_geo_long                                                   as lon,

    s.first_seen,
    s.last_seen

from representative as r
join story_stats as s using (story_key)
left join {{ ref('dim_country') }} as c
    on r.action_country_iso3 = c.country_iso3
