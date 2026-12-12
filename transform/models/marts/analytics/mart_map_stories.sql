{#-
    One row = one map point = one story (syndicated articles grouped).

    Importance: ln(1+sources) + ln(1+articles) + ln(1+outlets publishing it).
    Logarithmic so a few huge stories don't flatten the scale. Not rounded: DuckDB and
    Trino round halfway values differently, and the app formats it.
    The representative article is the one with an image and the most coverage.

    Colour (ADR-0009): for a story an LLM has classified, its class replaces the headline
    words of ADR-0008. The colour holds only if the representative article has an event
    of that colour between political actors (int_map__article_candidates, the same actor
    test), and that event becomes the primary one. Talk, other, or no such event:
    `other_news`. A story without a class keeps the word list's colour, and
    var story_classifier: rule turns the classes off.
-#}

{%- set event_fields = [
    'event_code', 'event_description', 'root_description', 'quad_class', 'goldstein_scale',
    'actor1_name', 'actor2_name', 'action_geo_type', 'action_geo_full_name',
    'action_country_iso3', 'action_geo_lat', 'action_geo_long',
] %}

with articles as (

    select * from {{ ref('int_map__articles') }}

),

story_stats as (

    select
        story_key,
        count(*)                                                        as n_articles,
        count(distinct source_name)                                     as n_outlets,
        {{ distinct_sample('source_name', 6, ', ') }}                   as outlets_sample,
        cast(sum(n_events) as bigint)                                   as n_events,
        max(max_num_sources)                                            as num_sources,
        max(max_num_articles)                                           as num_articles,
        min(first_seen)                                                 as first_seen,
        max(first_seen)                                                 as last_seen
    from articles
    group by 1

),

-- A subquery instead of QUALIFY, which Athena does not support. The final select lists
-- its columns, so article_rank stays behind.
representative as (

    select *
    from (
        select
            *,
            row_number() over (
                partition by story_key
                order by (image_url is not null) desc, max_num_sources desc,
                         max_num_articles desc, first_seen, source_url
            ) as article_rank
        from articles
    ) as ranked
    where article_rank = 1

),

classes as (

    select story_key, label
    from {{ ref('stg_enrichment__headline_classes') }}
    where {{ "true" if var('story_classifier') == 'model' else "false" }}

),

coloured as (

    select
        r.story_key,
        r.page_title,
        r.image_url,
        r.source_url,
        r.source_name,
        r.article_tone,
        r.persons_raw,
        r.organizations_raw,
        r.source_language,
        case
            when h.label is null then r.category_key
            when c.event_id is not null then c.category_key
            else 'other_news'
        end                                                             as category_key,
        case
            when h.label is null then r.category_name
            when c.event_id is not null then c.category_name
            else 'Other news'
        end                                                             as category_name,
        -- The words' topic still names the headline when both agree on its colour.
        case
            when h.label is null then r.topic_key
            when c.event_id is not null and {{ colour_group('r.category_key') }} = h.label
                then r.topic_key
        end                                                             as topic_key,
        case
            when h.label is null then r.topic_name
            when c.event_id is not null and {{ colour_group('r.category_key') }} = h.label
                then r.topic_name
        end                                                             as topic_name,
        r.event_category_key,
        r.is_corroborated,
        case when h.label is null then 'rule' else 'model' end          as colour_source,
        {%- for field in event_fields %}
        case when c.event_id is not null then c.{{ field }} else r.{{ field }} end
                                                                        as {{ field }},
        {%- endfor %}
        case when c.event_id is not null then c.avg_tone else r.event_avg_tone end
                                                                        as event_avg_tone
    from representative as r
    left join classes as h
        on r.story_key = h.story_key
    left join {{ ref('int_map__article_candidates') }} as c
        on r.source_url = c.source_url
        and h.label = c.colour

)

select
    substr({{ dbt.hash('r.story_key') }}, 1, 16)                        as story_id,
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
    ln(1 + s.num_sources) + ln(1 + s.num_articles) + ln(1 + s.n_outlets) as importance,

    r.category_key,
    r.category_name,
    r.topic_key,
    r.topic_name,
    r.event_category_key,
    r.is_corroborated,
    r.colour_source,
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

from coloured as r
-- ON rather than USING: Trino rejects r.story_key after USING (story_key)
join story_stats as s
    on r.story_key = s.story_key
left join {{ ref('dim_country') }} as c
    on r.action_country_iso3 = c.country_iso3
