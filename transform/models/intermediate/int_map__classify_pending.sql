{#-
    Map stories for the LLM to label (enrichment/headlines.py, ADR-0011): every story with
    a headline and no label yet. Empty when the map uses the word list (var
    story_classifier: rule), so a rollback also stops the spending.
-#}

with articles as (

    select story_key, page_title, first_seen
    from {{ ref('int_map__articles') }}
    where page_title is not null

),

labels as (

    select story_key
    from {{ ref('stg_enrichment__headline_labels') }}

)

select
    a.story_key,
    max(a.page_title)                                   as title,
    max(a.first_seen)                                   as last_seen
from articles as a
left join labels as l
    on a.story_key = l.story_key
where l.story_key is null
  and {{ "true" if var('story_classifier') == 'model' else "false" }}
group by a.story_key
