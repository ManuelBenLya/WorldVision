{#-
    One row per UCDP event. An event can appear in several releases: precedence is
    final > quarterly > monthly, then the newest release of a kind. Candidate events from
    years a final release already covers are dropped, because the final one decides
    which of them exist.
-#}

with events as (

    select
        try_cast(id as bigint)                           as event_id,
        try_cast(country_id as integer)                  as gw_code,
        country                                          as country_name,
        try_cast(try_cast(date_start as timestamp) as date) as date_start,
        try_cast(try_cast(date_end as timestamp) as date)   as date_end,
        try_cast(date_prec as integer)                   as date_precision,
        try_cast(type_of_violence as integer)            as type_of_violence,
        try_cast(best as integer)                        as fatalities_best,
        code_status,
        _release                                         as release_version,
        _release_kind                                    as release_kind,
        _release_order                                   as release_order,
        _ingested_at                                     as ingested_at
    from {{ source('ucdp', 'ged') }}

),

-- Release YY.n covers up to year 20YY - 1.
final_coverage as (

    select max(release_order) // 100 + 1999 as last_final_year
    from events
    where release_kind = 'final'

)

select
    e.*,
    m.country_iso3
from events as e
cross join final_coverage as f
left join {{ ref('ref_gw_to_iso3') }} as m
    on e.gw_code = m.gw_code
where e.release_kind = 'final'
   or f.last_final_year is null
   or year(e.date_start) > f.last_final_year
qualify row_number() over (
    partition by e.event_id
    order by
        case e.release_kind when 'final' then 1 when 'quarterly' then 2 else 3 end,
        e.release_order desc
) = 1
