{#-
    CAMEO event types with the root → base → code hierarchy and our own categories
    (ref_event_categories), designed for the instability index.
-#}

with codes as (

    select * from {{ ref('stg_reference__cameo_event_codes') }}

),

roots as (

    select event_code as event_root_code, event_description as root_description
    from codes
    where code_level = 2

),

bases as (

    select event_code as event_base_code, event_description as base_description
    from codes
    where code_level = 3

),

categories as (

    select * from {{ ref('ref_event_categories') }}

)

select
    codes.event_code,
    codes.event_description,
    codes.code_level,
    codes.event_base_code,
    bases.base_description,
    codes.event_root_code,
    roots.root_description,
    categories.category_key,
    categories.category_name,
    codes.event_code = '057'                         as is_formal_agreement,
    categories.category_key = 'protest'              as is_protest,
    categories.category_key = 'armed_violence'       as is_armed_violence
-- ON rather than USING: Trino rejects codes.event_root_code after USING (event_root_code)
from codes
left join roots on codes.event_root_code = roots.event_root_code
left join bases on codes.event_base_code = bases.event_base_code
left join categories on codes.event_root_code = categories.event_root_code
