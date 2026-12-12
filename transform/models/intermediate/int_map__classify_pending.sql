{#-
    Map stories for the LLM to classify (enrichment/headlines.py, ADR-0009). Each has a
    headline, an event between political actors of some colour, and no class yet. Only
    such stories can take a colour, so the rest are never sent. Empty when the map uses
    the word list (var story_classifier: rule), so a rollback also stops the spending.
-#}

with articles as (

    select story_key, page_title, first_seen, source_url
    from {{ ref('int_map__articles') }}
    where page_title is not null

),

candidate_articles as (

    select distinct source_url
    from {{ ref('int_map__article_candidates') }}

),

classes as (

    select story_key
    from {{ ref('stg_enrichment__headline_classes') }}

)

select
    a.story_key,
    max(a.page_title)                                   as title,
    max(a.first_seen)                                   as last_seen
from articles as a
join candidate_articles as c
    on a.source_url = c.source_url
left join classes as h
    on a.story_key = h.story_key
where h.story_key is null
  and {{ "true" if var('story_classifier') == 'model' else "false" }}
group by a.story_key
