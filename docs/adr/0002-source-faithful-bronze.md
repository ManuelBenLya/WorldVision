# ADR-0002 · Source-faithful bronze: all text, one Parquet per slot

- **Status:** accepted
- **Date:** 2026-12-01

## Context

GDELT publishes a 61-column TSV every 15 minutes. It is an automated system: formats can
change and unexpected values appear. We also need to reprocess any slot (backfills,
fixes) without duplicating data.

## Decision

1. **Every column is stored as `string`** in bronze. Typing happens in dbt
   (`stg_gdelt__events`) with `try_cast`, and a singular test
   (`assert_gdelt_casts_succeed`) measures how many values could not be converted: it
   warns at 1 and fails above 100.
2. **One file per slot** at `bronze/gdelt_events/date=YYYY-MM-DD/<YYYYMMDDHHMMSS>.parquet`.
   The path is deterministic, so reprocessing a slot **overwrites** the file: ingestion is
   idempotent by construction.
3. **Atomic writes** (temporary file + `os.replace`): a reader never sees a half-written
   Parquet.
4. **Lineage columns**: `_source_file`, `_slot_ts` and `_ingested_at`. `fct_events` is
   incremental on `_ingested_at`, not on the event date, so a backfill of old days is
   processed too.

## Consequences

- ✅ A weird value never breaks ingestion; the problem surfaces in dbt tests.
- ✅ Reprocessing is safe (verified: re-ingesting a slot with `--overwrite` leaves
  `fct_events` with the same row count).
- ⚠️ Many small files (96 a day). Acceptable at this scale; a daily compaction can be
  added if needed.
- ⚠️ Changing a dimension used by the incremental model (e.g. the FIPS → ISO-3 mapping)
  requires `dbt build --full-refresh -s fct_events+`.
