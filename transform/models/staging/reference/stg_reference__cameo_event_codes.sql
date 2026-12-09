{#-
    CAMEO codes: GDELT's official table (regenerate with `worldvision reference refresh`)
    plus codes missing from it that show up in the data (manual *_extra seed).
-#}

with official as (

    select event_code, event_description, 'gdelt_lookup' as code_source
    from {{ ref('ref_cameo_event_codes') }}

),

extra as (

    select event_code, event_description, 'manual_extra' as code_source
    from {{ ref('ref_cameo_event_codes_extra') }}
    where event_code not in (select event_code from official)

),

unioned as (

    select * from official
    union all
    select * from extra

)

select
    event_code,
    event_description,
    code_source,
    substr(event_code, 1, 3) as event_base_code,  -- Trino has no left()
    substr(event_code, 1, 2) as event_root_code,
    length(event_code)  as code_level
from unioned
