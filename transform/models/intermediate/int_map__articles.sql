{#-
    Map base: one row per article (news item) in the map window, with its "primary event",
    its category and topic, and the GKG headline and image.

    * Window: `map_window_days` back from the LATEST data point (not from "now"), so it
      behaves the same with historical data and in CI.
    * Category (ADR-0008): GDELT codes CAMEO events in any sentence of any article
      (company news, weather, crime, sport), so the primary event's category alone was
      right for about 1 coloured story in 10. A story is coloured only when two
      independent signals agree:
        - its headline names a topic (ref_story_topics, by the whole words and phrases
          of ref_story_topic_words: "airstrike", "protesters", "summit") that vouches for
          the event's category (ref_story_topic_categories);
        - the event is between political actors: two different countries, or an
          international organisation and a country, or (violence and coercion) an armed
          group on either side; for a protest, anyone but a business.
      The primary event is the best such event, then the root event with the most
      coverage. An article with none becomes `other_news`, with no topic.
    * story_key groups syndicated articles (same headline across outlets): normalized
      headline without the " - Outlet" / " | Outlet" suffix, lowercase, every run of
      characters other than a-z and 0-9 turned into one space ([[:alnum:]] would keep
      accented letters in Trino and not in DuckDB). No headline: the URL itself.
-#}

{{ config(materialized='table') }}

{#- The pattern is anchored at the end, so it matches at most once: DuckDB (first match)
    and Trino (every match) agree. -#}
{%- set title_without_outlet -%}
    lower(regexp_replace(a.page_title, '\s+[|\-–—]\s+[^|\-–—]{1,40}$', ''))
{%- endset %}

with window_events as (

    select e.*
    from {{ ref('int_events__categorized') }} as e
    where e.date_added > {{ map_window_start() }}
      and not e.is_backdated
      and e.action_geo_lat is not null
      and e.action_geo_long is not null
      and e.source_url is not null

),

per_article as (

    select
        source_url,
        count(*)                as n_events,
        max(num_sources)        as max_num_sources,
        max(num_articles)       as max_num_articles,
        min(date_added)         as first_seen
    from window_events
    group by 1

),

articles as (

    select * from {{ ref('int_gdelt__articles') }}

),

topics as (

    select * from {{ ref('ref_story_topics') }}

),

-- Each map article's headline in the story_key form, padded with spaces so that a word
-- or phrase only matches whole.
headlines as (

    select
        a.document_url,
        ' ' || trim({{ regexp_replace_all(title_without_outlet, '[^a-z0-9]+', ' ') }}) || ' ' as headline
    from articles as a
    join per_article as pa
        on a.document_url = pa.source_url

),

-- The topics each headline names.
article_topics as (

    select distinct
        h.document_url,
        t.topic_key,
        t.priority
    from headlines as h
    join {{ ref('ref_story_topic_words') }} as w
        on strpos(h.headline, ' ' || w.word || ' ') > 0
    join topics as t
        on w.topic_key = t.topic_key

),

-- The most specific headline topic that vouches for each event between political actors.
-- NULL country codes fail the <> test and fall through to the next condition.
event_support as (

    select
        e.event_id,
        min(t.priority) as support_priority
    from window_events as e
    join article_topics as t
        on e.source_url = t.document_url
    join {{ ref('ref_story_topic_categories') }} as tc
        on t.topic_key = tc.topic_key
        and e.category_key = tc.category_key
    where case
        when e.category_key = 'protest'
            then e.actor1_code is not null and coalesce(e.actor1_type1_code, '') not in ('BUS', 'MNC')
        when e.actor1_code is null or e.actor2_code is null then false
        when e.actor1_country_code <> e.actor2_country_code then true
        when e.actor1_code like 'IGO%'
            then e.actor2_country_code is not null or e.actor2_code like 'IGO%'
        when e.actor2_code like 'IGO%' then e.actor1_country_code is not null
        when e.category_key in ('armed_violence', 'coercion')
            then e.actor1_type1_code in ('MIL', 'REB', 'INS', 'SEP', 'UAF', 'RAD')
                or e.actor2_type1_code in ('MIL', 'REB', 'INS', 'SEP', 'UAF', 'RAD')
        else false
    end
    group by 1

),

-- A subquery instead of QUALIFY, which Athena does not support. The final select lists
-- its columns, so event_rank stays behind.
primary_event as (

    select *
    from (
        select
            e.*,
            s.support_priority,
            row_number() over (
                partition by e.source_url
                order by
                    case when s.support_priority is null then 1 else 0 end,
                    e.is_root_event desc,
                    e.num_articles desc,
                    e.num_sources desc,
                    e.event_id
            ) as event_rank
        from window_events as e
        left join event_support as s
            on e.event_id = s.event_id
    ) as ranked
    where event_rank = 1

)

select
    p.source_url,
    coalesce(
        nullif(trim({{ regexp_replace_all(title_without_outlet, '[^a-z0-9]+', ' ') }}), ''),
        p.source_url
    )                                                   as story_key,

    a.page_title,
    a.image_url,
    coalesce(a.source_name, p.source_domain)            as source_name,
    a.tone                                              as article_tone,
    a.persons_raw,
    a.organizations_raw,
    a.source_language,
    a.document_url is not null                          as has_gkg_match,

    agg.n_events,
    agg.max_num_sources,
    agg.max_num_articles,
    agg.first_seen,

    p.event_id                                          as primary_event_id,
    p.event_code,
    p.event_description,
    p.root_description,
    case when p.support_priority is not null then p.category_key else 'other_news' end
                                                        as category_key,
    case when p.support_priority is not null then p.category_name else 'Other news' end
                                                        as category_name,
    p.category_key                                      as event_category_key,
    p.support_priority is not null                      as is_corroborated,
    tp.topic_key,
    tp.topic_name,
    p.quad_class,
    p.goldstein_scale,
    p.avg_tone                                          as event_avg_tone,
    p.actor1_name,
    p.actor2_name,
    p.action_geo_type,
    p.action_geo_full_name,
    p.action_country_iso3,
    p.action_geo_lat,
    p.action_geo_long

from primary_event as p
-- ON rather than USING: Trino rejects p.source_url after USING (source_url)
join per_article as agg
    on p.source_url = agg.source_url
left join articles as a
    on p.source_url = a.document_url
left join topics as tp
    on p.support_priority = tp.priority
