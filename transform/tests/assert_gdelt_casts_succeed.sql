{#-
    Bronze stores everything as text; staging types it with try_cast (NULL on failure).
    This test finds source values that could not be converted: warns at 1 row and fails
    above 100 (GDELT format change). Only recently ingested rows are checked; raise
    quality_lookback_days to audit the history.
-#}
{{ config(severity='error', warn_if='>0', error_if='>100') }}

select
    _source_file,
    GLOBALEVENTID,
    SQLDATE,
    DATEADDED,
    GoldsteinScale,
    AvgTone,
    NumMentions
from {{ source('gdelt', 'events') }}
where _ingested_at >= current_timestamp - interval '{{ var("quality_lookback_days") }}' day
  and (
      (GLOBALEVENTID is not null and try_cast(GLOBALEVENTID as bigint) is null)
   or (SQLDATE is not null and try_strptime(SQLDATE, '%Y%m%d') is null)
   or (DATEADDED is not null and try_strptime(DATEADDED, '%Y%m%d%H%M%S') is null)
   or (GoldsteinScale is not null and try_cast(GoldsteinScale as double) is null)
   or (AvgTone is not null and try_cast(AvgTone as double) is null)
   or (NumMentions is not null and try_cast(NumMentions as integer) is null)
  )
