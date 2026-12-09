{#-
    Map base: one row per article (news item) in the map window, with its "primary event"
    and the GKG headline and image.

    * Window: `map_window_days` back from the LATEST data point (not from "now"), so it
      behaves the same with historical data and in CI.
    * Primary event of an article: the root event with the most coverage.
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

-- A subquery instead of QUALIFY, which Athena does not support. The final select lists
-- its columns, so event_rank stays behind.
primary_event as (

    select *
    from (
        select
            *,
            row_number() over (
                partition by source_url
                order by is_root_event desc, num_articles desc, num_sources desc, event_id
            ) as event_rank
        from window_events
    ) as ranked
    where event_rank = 1

),

articles as (

    select * from {{ ref('int_gdelt__articles') }}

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
    p.category_key,
    p.category_name,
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
