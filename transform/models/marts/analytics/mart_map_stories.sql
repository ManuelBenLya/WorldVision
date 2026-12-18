{#-
    One row = one map point = one story: syndicated articles grouped by headline
    (story_key), and the stories about the same event grouped by what their headlines say
    (map_key, ADR-0012). n_stories counts the headlines a point stands for; the panel lists
    the others (mart_map_story_headlines).

    Importance (picks the stories the map shows and sizes their dots):
      ln(1 + distinct headlines)
      + 0.05 * (ln(1 + GDELT sources) + ln(1 + GDELT articles))
      + importance_country_balance * ln(busiest country's stories / this country's stories)
    Distinct headlines count newsrooms that wrote the story, not copies: a chain's or a
    wire's syndicated copies share one headline (domains counted chain papers apart).
    GDELT's counts, about the event extracted from the article rather than the story,
    only break ties. The last term is a bonus for countries with less news, so that the
    one with the most stories does not fill the map; within a country it is the same for
    every story, so it never changes their order there. Logarithmic so a few huge
    stories don't flatten the scale, and never negative (the density view weighs points
    by it). Not rounded: DuckDB and Trino round halfway values differently, and the app
    formats it.
    The representative article is the one with an image and the most coverage, across
    every story of the group: its headline names the point.

    Type and place (ADR-0011): an LLM reads each story's headline for its news type
    (ref_news_types: three colour the map, the others are grey and named) and the country
    where it happens. A coloured type colours the point (map_colour) only when the
    representative article has an event of that colour between political actors (the actor
    test of ADR-0008): the LLM also reads statements about a war as conflict and company
    deals as cooperation. An unconfirmed story keeps its type, in grey. The point is the
    city the headline names in that country (int_map__headline_places, geo_source =
    headline); else the representative article's best event in that country
    (int_map__article_places, an event of the story's colour first), unless it is less
    precise than a city and the headline names a region; else the country's point
    (int_map__country_points). A global story (world markets, the climate) has no
    place and no point. When the headline does not say where, the point stays where GDELT
    put the article's primary event. A story not labelled yet keeps the word list's colour
    (ADR-0008) and GDELT's place, and var story_classifier: rule turns the labels off.
-#}

{%- set event_fields = [
    'event_code', 'event_description', 'root_description', 'quad_class', 'goldstein_scale',
    'actor1_name', 'actor2_name', 'action_geo_type', 'action_geo_full_name',
    'action_country_iso3', 'action_geo_lat', 'action_geo_long',
] %}

with articles as (

    select a.*, g.map_key
    from {{ ref('int_map__articles') }} as a
    join {{ ref('int_map__story_groups') }} as g
        on a.story_key = g.story_key

),

story_stats as (

    select
        map_key,
        count(distinct story_key)                                       as n_stories,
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
                partition by map_key
                order by (image_url is not null) desc, max_num_sources desc,
                         max_num_articles desc, first_seen, source_url
            ) as article_rank
        from articles
    ) as ranked
    where article_rank = 1

),

labels as (

    select story_key, news_type, country_iso3, is_global
    from {{ ref('stg_enrichment__headline_labels') }}
    where {{ "true" if var('story_classifier') == 'model' else "false" }}

),

places as (

    select * from {{ ref('int_map__article_places') }}

),

headline_places as (

    select story_key, place_precision, place_name, lat, lon
    from {{ ref('int_map__headline_places') }}
    where {{ "true" if var('story_classifier') == 'model' else "false" }}

),

-- The colours each article has an event of between political actors.
confirmed as (

    select distinct source_url, place as colour from places where place <> 'any'

),

placed as (

    select
        r.*,
        l.story_key is not null                                         as is_labelled,
        coalesce(
            l.news_type,
            {{ colour_group('r.category_key') }},
            'unclassified'
        )                                                               as news_type,
        -- The word list's colour is confirmed by actors already (ADR-0008).
        case
            when l.story_key is null then {{ colour_group('r.category_key') }}
            when cf.source_url is not null then l.news_type
        end                                                             as map_colour,
        case
            when l.is_global then 'global'
            when l.country_iso3 is null then 'gdelt'
            -- The headline's city; its region only when the article has no event in a
            -- city of the country (an event's city is more precise than a region).
            when hp.place_precision = 'city' then 'headline'
            when hp.story_key is not null
                and coalesce(
                    case when pc.event_id is not null then pc.action_geo_type
                         else pa.action_geo_type end,
                    1
                ) not in (3, 4) then 'headline'
            when pc.event_id is not null or pa.event_id is not null then 'event'
            when cp.country_iso3 is not null then 'country'
            else 'gdelt'
        end                                                             as geo_source,
        l.country_iso3                                                  as label_country,
        cp.country_name                                                 as point_name,
        cp.lat                                                          as point_lat,
        cp.lon                                                          as point_lon,
        hp.place_precision                                              as headline_precision,
        hp.place_name                                                   as headline_place,
        hp.lat                                                          as headline_lat,
        hp.lon                                                          as headline_lon,
        -- The event in the label's country: of the story's colour if it has one there.
        coalesce(pc.event_id, pa.event_id)                              as place_event_id,
        {%- for field in event_fields + ['category_key', 'category_name', 'avg_tone'] %}
        case when pc.event_id is not null then pc.{{ field }} else pa.{{ field }} end
                                                                        as place_{{ field }},
        {%- endfor %}
        l.news_type                                                     as label_type
    from representative as r
    left join labels as l
        on r.story_key = l.story_key
    left join places as pc
        on r.source_url = pc.source_url
        and l.country_iso3 = pc.action_country_iso3
        and l.news_type = pc.place
    left join places as pa
        on r.source_url = pa.source_url
        and l.country_iso3 = pa.action_country_iso3
        and pa.place = 'any'
    left join {{ ref('int_map__country_points') }} as cp
        on l.country_iso3 = cp.country_iso3
    left join headline_places as hp
        on r.story_key = hp.story_key
    left join confirmed as cf
        on r.source_url = cf.source_url
        and l.news_type = cf.colour

),

coloured as (

    select
        p.map_key,
        p.story_key,
        p.page_title,
        p.image_url,
        p.source_url,
        p.source_name,
        p.article_tone,
        p.persons_raw,
        p.organizations_raw,
        p.source_language,
        p.news_type,
        t.news_type_name,
        p.map_colour,
        -- The words' topic still names the headline when they agree on its colour.
        case
            when {{ colour_group('p.category_key') }} = p.news_type then p.topic_key
        end                                                             as topic_key,
        case
            when {{ colour_group('p.category_key') }} = p.news_type then p.topic_name
        end                                                             as topic_name,
        p.is_corroborated,
        case when p.is_labelled then 'model' else 'rule' end            as colour_source,
        p.geo_source,
        -- The event in the label's country when the article has one there (the point is
        -- the headline's place or that event), else the primary event.
        case when p.place_event_id is not null then p.place_event_id else p.primary_event_id end
                                                                        as primary_event_id,
        case
            when p.place_event_id is not null then p.place_category_key else p.event_category_key
        end                                                             as category_key,
        case
            when p.place_event_id is not null then p.place_category_name
            else p.event_category_name
        end                                                             as category_name,
        {%- for field in event_fields if not field.startswith('action_') %}
        case when p.place_event_id is not null then p.place_{{ field }} else p.{{ field }} end
                                                                        as {{ field }},
        {%- endfor %}
        case when p.place_event_id is not null then p.place_avg_tone else p.event_avg_tone end
                                                                        as event_avg_tone,
        case p.geo_source
            when 'headline' then case p.headline_precision when 'city' then 4 else 5 end
            when 'event' then p.place_action_geo_type
            when 'country' then 1
            when 'gdelt' then p.action_geo_type
        end                                                             as action_geo_type,
        case p.geo_source
            -- A city named as its country (Singapore, Hong Kong) is not repeated.
            when 'headline' then case
                when {{ place_key('p.headline_place') }} = {{ place_key('c.country_name') }}
                    then p.headline_place
                else p.headline_place || coalesce(', ' || c.country_name, '')
            end
            when 'event' then p.place_action_geo_full_name
            when 'country' then p.point_name
            when 'gdelt' then p.action_geo_full_name
        end                                                             as action_geo_full_name,
        case p.geo_source
            when 'headline' then p.label_country
            when 'event' then p.label_country
            when 'country' then p.label_country
            when 'gdelt' then p.action_country_iso3
        end                                                             as action_country_iso3,
        case p.geo_source
            when 'headline' then p.headline_lat
            when 'event' then p.place_action_geo_lat
            when 'country' then p.point_lat
            when 'gdelt' then p.action_geo_lat
        end                                                             as action_geo_lat,
        case p.geo_source
            when 'headline' then p.headline_lon
            when 'event' then p.place_action_geo_long
            when 'country' then p.point_lon
            when 'gdelt' then p.action_geo_long
        end                                                             as action_geo_long
    from placed as p
    join {{ ref('ref_news_types') }} as t
        on p.news_type = t.news_type
    left join {{ ref('stg_reference__countries') }} as c
        on p.label_country = c.country_iso3

),

-- The stories each country has in the window, among those the map can show (a global
-- story's country is null, a key of its own here). The busiest country gets no bonus.
country_volume as (

    select
        coalesce(action_country_iso3, '')                               as country_key,
        count(*)                                                        as n_country_stories
    from coloured
    where news_type <> 'no_headline'
    group by 1

),

country_bonus as (

    select
        v.country_key,
        -- Cast first: Trino truncates integer division.
        ln(cast(b.n_busiest as double) / v.n_country_stories)           as bonus
    from country_volume as v
    cross join (select max(n_country_stories) as n_busiest from country_volume) as b

)

select
    substr({{ dbt.hash('r.map_key') }}, 1, 16)                          as story_id,
    r.story_key                                                         as lead_story_key,
    coalesce(
        r.page_title,
        r.event_description || ' · ' || coalesce(r.action_geo_full_name, 'unknown location')
    )                                                                   as title,
    r.page_title is not null                                            as has_title,
    r.image_url,
    r.source_url,
    r.source_name,
    s.outlets_sample,
    s.n_stories,
    s.n_outlets,
    s.n_articles,
    s.n_events,
    s.num_sources,
    s.num_articles,
    ln(1 + s.n_stories)
        + 0.05 * (ln(1 + s.num_sources) + ln(1 + s.num_articles))
        -- A story hidden from the map (no_headline) may have no country volume.
        + {{ var('importance_country_balance') }} * coalesce(cb.bonus, 0)  as importance,

    r.news_type,
    r.news_type_name,
    r.map_colour,
    r.topic_key,
    r.topic_name,
    r.is_corroborated,
    r.colour_source,
    r.geo_source,
    r.primary_event_id,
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

from coloured as r
-- ON rather than USING: Trino rejects r.map_key after USING (map_key)
join story_stats as s
    on r.map_key = s.map_key
left join {{ ref('dim_country') }} as c
    on r.action_country_iso3 = c.country_iso3
left join country_bonus as cb
    on coalesce(r.action_country_iso3, '') = cb.country_key
