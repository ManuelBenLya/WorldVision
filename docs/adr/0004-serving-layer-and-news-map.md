# ADR-0004 · Parquet serving layer and news map design

- **Status:** accepted
- **Date:** 2026-12-01
- **Amended by:** ADR-0008 (story colours need the headline and the actors to agree)

## Context

Phase 1 ends with a dashboard and an **interactive world map**: click an event → image and
information, filters to avoid clutter, and near-real-time data. Three problems:

1. **Concurrency**: DuckDB allows a single writer and Airflow runs `dbt build` every
   15 min. If the app read the warehouse directly it would block dbt or fail.
2. **Images and headlines**: GDELT Events has neither.
3. **Clutter**: about 117,000 events a day but only 6,800 distinct coordinates. 23% of
   events only name the country and would be drawn at its centroid.

## Decisions

### Serving layer (`serving/export.py`)
After each `dbt build` the dashboard marts are exported to `data/serving/*.parquet` with
atomic writes, plus a `_manifest.json` with the time of the latest data point. The app
only reads those files:

- Readers never block the writer nor see half-written data.
- The Streamlit cache is keyed on the file `mtime`, so it reloads as soon as there is a
  new export. A fragment watches the manifest every 60 s.
- It is the same interface the phase 4 API (FastAPI) will consume, and what would be
  uploaded to a cloud deployment.

### Images and headlines: GKG
We ingest the **GDELT GKG**, projecting 11% of its columns, and join by URL
(`Events.SOURCEURL = GKG.DocumentIdentifier`). Measured on real data: 100% of events
match their article, 92% have an image and 100% a headline. Images are **not copied**:
they are linked from the original outlet (`referrerpolicy="no-referrer"`) with a fallback
icon.

### Map unit: the grouped story
One point = one story (`mart_map_stories`), not one CAMEO event:

- each article produces about 5 events, and headline and image belong to the article;
- syndicated articles (same normalized headline) are grouped into one story;
- the detail panel still shows the extracted CAMEO events (`mart_map_story_events`).

Importance = `ln(1+sources) + ln(1+articles) + ln(1+outlets)`. Logarithmic so a few huge
stories don't flatten the scale.

### Anti-clutter
Defaults: 24 h window, the 750 most important stories, no noisy categories (statements
and verbal tension; since ADR-0008, "Other news") and **no country-only events**, which a
toggle enables. Stories sharing a coordinate are spread in a **deterministic spiral** so
all of them are clickable. There is also a density view (weighted heatmap).

### Colour
Validated palette (dataviz skill, `--pairs all`): a map compares every colour against
every other, so the maximum is **3 categorical colours**. The 10 categories collapse into
conflict, protests and cooperation, plus grey for the rest. The filter still works on the
detailed categories. Since ADR-0008 a story only takes a colour when its headline and the
actors of one of its events agree.

### Technology
Streamlit + pydeck (WebGL, selection with `on_select`) in phase 1. In phase 4 the live
map moves to **FastAPI + MapLibre GL** (native marker clustering, updates without losing
the view, data pushed over SSE), reusing `mart_map_stories`.

## Consequences

- ✅ App and pipeline are decoupled. The app works even with Airflow stopped.
- ✅ The expensive work (GKG, grouping, importance) is independent of the UI.
- ⚠️ Downloading GKG weighs about 670 MB/day, though only about 43 MB/day is stored. It is
  only ingested for the map window (7 days by default).
- ⚠️ Every Streamlit interaction reruns the script. If the map loses its zoom on refresh,
  that is the main reason to move to MapLibre in phase 4.
- ⚠️ Grouping by headline is a heuristic: two different stories with the same generic
  headline would merge. Unlikely within a 7-day window; documented here.

## Amendment (2026-12-11): the map leaves Streamlit in Phase 3

The move to MapLibre GL planned for Phase 4 happened in Phase 3, and without FastAPI.
A static web app reads the serving layer straight from the browser ([ADR-0007](0007-static-web-front-end.md)).
The SSE push planned for Phase 4 was dropped with the phase ([ADR-0010](0010-no-streaming-phase.md)).

- **The serving layer keeps its role:** atomic snapshots behind a manifest.
- **Its contract is now version 2:**
  - every export is a run under `runs/<run_id>/`;
  - the manifest lists each file;
  - dbt views in `transform/models/serving/` shape the stories for the browser. Map
    points are split by day, and details and events by shard.
- **The map design above carries over unchanged:** story unit, importance, defaults,
  spiral, density view, and the three categorical colours plus grey.
- **Streamlit is retired.** With it go the cache on file `mtime` and the rerun-per-click
  limitation.
