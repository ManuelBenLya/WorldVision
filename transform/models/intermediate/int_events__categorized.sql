{#-
    fct_events plus a robust event type classification.

    GDELT sometimes emits leaf codes missing from the CAMEO table (e.g. "1213") or invalid
    markers ("---"). Instead of dropping the event:
      * the category comes from the ROOT code (2 digits), which is always reliable;
      * the description falls back to the closest known level: leaf → base → root.
    No descriptions are made up for non-existent codes.
-#}

with types as (

    select event_code, event_description from {{ ref('dim_event_type') }}

),

categories as (

    select event_root_code, category_key, category_name
    from {{ ref('ref_event_categories') }}

)

select
    e.*,
    c.category_key,
    c.category_name,
    coalesce(leaf.event_description, base.event_description, root.event_description)
                                                    as event_description,
    root.event_description                          as root_description,
    leaf.event_code is not null                     as is_known_event_code
from {{ ref('fct_events') }} as e
left join categories as c on e.event_root_code = c.event_root_code
left join types as leaf on e.event_code = leaf.event_code
left join types as base on e.event_base_code = base.event_code
left join types as root on e.event_root_code = root.event_code
