# Data quality log

Real problems found while profiling the data, how they were detected and how they were
solved. Initial sample: 2 days of GDELT (2026-11-29 to 2026-12-01), 192 slots, 206,480
events; later extended to 90 days of events and 7 days of GKG.

| # | Problem | How it was detected | Impact | Fix |
|---|---|---|---|---|
| 1 | GDELT announces `http://` URLs in `lastupdate.txt` that answer **301** with an empty body | The first download returned a 0-byte "zip" | Ingestion would have stored empty files | Normalize to `https://` (`parse_lastupdate`) and verify the published MD5 |
| 2 | **Backdated events**: `SQLDATE` in 2016 on events published in 2026 | Profiling `min(event_date)` against `min(date_added)` | 0.67% of events (1,376). They would show up on the wrong day | `is_backdated` flag (configurable `backdated_threshold_days = 30`); aggregates use the publication day and exclude backdated events |
| 3 | **GDELT geolocates with FIPS 10-4**, not ISO | Known from the docs; verified by joining with GeoNames | Without translation no other source can be joined | `int_fips_to_iso3` built from GeoNames |
| 4 | **Old or special** FIPS codes: `RB` (Serbia; GeoNames uses `RI`), `GZ` (Gaza), `WQ` and `HQ` (US islands) | 180 events with unmapped FIPS after the first load | Serbia vanished from the analysis | `ref_fips_overrides` seed + `assert_action_fips_mapped` test (warning) flagging any new unmapped FIPS |
| 5 | Codes that are not countries: `OS` (oceans), `OC` (Indian Ocean) | Same profiling | Noise in per-country aggregates | `ref_fips_non_country` seed: excluded explicitly and documented |
| 6 | CAMEO code `106` ("Demand withdrawal") **missing** from GDELT's official lookup although present in the data | `relationships` test on `fct_events.event_code` → `dim_event_type` (warning, 5 rows) | Events without category | Manual `ref_cameo_event_codes_extra` seed, separate from the regenerable CSV so a refresh does not erase it |
| 7 | **The Namibia trap**: the literal `NA` (Namibia's ISO-2 and North America's continent code) loads as NULL | Known dbt/agate behaviour; covered by a regression test | Namibia without ISO-2 and North America without continent | Rebuilt in `stg_reference__countries` + `assert_namibia_iso2_preserved` test |
| 8 | **One syndicated story produces several events** (e.g. a Fox News article republished by a local station) | Manual inspection of events with code `106` | Inflates counts of heavily replicated stories | **Solved on the map:** `mart_map_stories` groups articles by normalized headline. **Pending (phase 2)** in country aggregates: fingerprint `(event_code, actor1, actor2, country, day)` |
| 9 | CAMEO category "19 FIGHT" mixes **crime and police violence with armed conflict** | The US has 3,911 "armed violence" events against 235 protests in 2 days | Overstates conflict in countries with heavy crime coverage | **Pending (phase 2):** cross-validation with ACLED/UCDP and normalization by coverage volume |
| 10 | Slot names run **ahead of the clock**: file `…210000` is published around 20:49 UTC | Comparing `lastupdate.txt` with server time | A DAG computing "the current slot" would request files that don't exist yet | The DAG uses an overlapping window (1 h before, 30 min after) and treats 404 as "not published yet" |
| 11 | **23% of events only name the country** (`ActionGeo_Type = 1`) and are geolocated at its centroid | Distribution of `action_geo_type` | On a map, thousands of points stacked at each country's centre (e.g. "United States", 1,796 times in 24 h) | The map hides them by default (toggle to show them). Stories sharing a city coordinate are spread in a spiral |
| 12 | **GDELT's main feed only contains English-language media**: `TranslationInfo` is empty | Profiling GKG columns | Coverage bias towards the English-speaking world: US, UK and India dominate counts | Documented. Other languages (about 65, machine translated) come in separate `*.translation.*` files; adding them is a new `Feed` (see `ingestion/gdelt/core.py`). Ratio metrics in the dashboard (protests per 1,000 events) soften the bias |
| 13 | GKG's `DATE` column **clashes with the `date` partition column** added by Hive partitioning (DuckDB is case-insensitive) | DuckDB binder error in `stg_gdelt__gkg` | The model does not compile | The GKG source is read without `hive_partitioning` (we don't filter on that column) |
| 14 | Occasional **invalid UTF-8** in GKG | Known from GDELT docs; covered by a test | Untreated, pyarrow aborts the whole slot | Decode with `errors="replace"` before parsing (`test_parse_gkg_tolerates_invalid_utf8`) |
| 15 | CAMEO code `1213` ("Reject judicial cooperation") also **missing** from the official lookup | Same `relationships` test as item 6 (33 rows) | Events without category | Added to `ref_cameo_event_codes_extra` |
| 16 | A few events carry `---` instead of an event code | Same test (5 rows) | Events without category | **Open:** left as is; the test stays a warning |
| 17 | `make ci` **overwrote a real bronze slot** with the test fixture, which shares its slot name | Row counts of slot `20261201210000` after a local run | Real data silently replaced | `make ci` now uses an isolated `.ci-data/`; slot restored with `backfill --overwrite` |
| 18 | A one-year backfill made the scheduled `dbt build` **exhaust RAM and swap**: DuckDB had no memory limit | The scheduler container died with exit 137; `systemd-oomd` in the system journal | The run restarted in a loop and the whole machine slowed down | DuckDB `memory_limit` (4 GB) in `profiles.yml`, a memory cap on the scheduler, and bulk loads run with the DAG stopped |
| 19 | `int_country_daily_signals` **failed on every incremental run**: its `ref` inside `is_incremental()` was not inferred | First scheduled build after the model was created | The index stopped updating | `depends_on` hint; the end-to-end test now runs `dbt build` twice |
| 20 | Quality tests on staging **scanned the whole year** of Parquet every 15 min, concurrently | `dbt` killed at the 9 GB container cap (kernel cgroup OOM) | Runs failed and retried | Tests limited to `quality_lookback_days`, one dbt thread. Peak in the container went from over 9 GB to 5.7 GB |
| 21 | About a third of 2026 candidate fatalities carry a **provisional code status** ("Check …") | Profiling `code_status` in the quarterly release (36% of deaths) | Dropping them would hide large events; keeping them includes unconfirmed coding | Kept; the final release replaces them. To revisit in the sensitivity analysis |
| 22 | Some UCDP events **span weeks or months** and hold many deaths | Profiling `date_prec` 4 and 5 (about half of the deaths in the quarterly release) | Assigning them to `date_start` distorts monthly figures; 12-month totals are barely affected | **Open:** handle in the monthly validation |
| 23 | **Hours never ingested** on 2026-12-03 and 12-04 (21 and 29 slots) while the laptop was off, besides the gap after Airflow stopped | Hours per `date_added_day` in `fct_events` on Athena, after the gap backfill | Those days' counts and index inputs were low | Backfilled into S3 by the `ingest` Lambda with a `start`/`end` range, then a daily transform with `bronze_lookback_days: 7`. The rest of the year has at least 94 slots a day. The local lake still lacks them |
| 24 | Lambda has **no `/dev/shm`**, and dbt creates multiprocessing locks when it imports its manifest and registers the adapter | First `transform` run in Lambda: `FileNotFoundError` from `SemLock` | dbt could not start | `handlers.use_thread_locks()` swaps in threading locks before dbt is imported (dbt runs models in threads); reproduced locally with `docker run --ipc=none` |
| 25 | The CAMEO category of one event **misclassified most map stories**: GDELT codes events in any sentence of any article (sport, company news, weather, crime) | Hand-labelled headlines of two days (`validation/story_labels.csv`) | 12% of the default map's coloured points had the right colour | A story is coloured only when its headline names a topic that vouches for an event between political actors (ADR-0008): 61% on a held-out day. GKG themes were measured and rejected (13%) |
| 26 | **Numeric HTML entities** in GKG headlines (`&#x2013;`, `&#xA0;`, `&#x20AC;`; 543 different ones) were left as text: `html_unescape` decoded only the named ones | Reading headlines of the gold day; then profiling the map window: 9.5% of a day's titled stories (1,889 of 19,948) | The web showed them raw, and an encoded dash kept the outlet suffix (" &#x2013; Winnipeg Free Press") in the story key, so syndicated copies did not group | `html_unescape` decodes every numeric entity (DuckDB splits around them; Trino's `regexp_replace` takes a function) and turns no-break and zero-width spaces into plain text. 0 left; the 14-day map window has 1,134 fewer stories. Test `assert_map_headlines_unescaped` warns above 0.5% |

## Lesson on incremental models

Fixing the FIPS mapping (items 4 and 5) does **not** fix rows already loaded into
`fct_events`, because it is incremental. You need:

```bash
dbt build --full-refresh --select fct_events+
```

A large backfill also lands inside the `incremental_lookback_hours` window, so the next
incremental runs process all of it again. Stop Airflow, backfill, and run
`dbt build --full-refresh` by hand. Restart the DAG once the newest `ingested_at` in
`fct_events` is more than the lookback past the backfill.
