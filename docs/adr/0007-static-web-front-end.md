# ADR-0007 · A static web front end on CloudFront

- **Status:** accepted
- **Date:** 2026-12-11
- **Supersedes:** the Streamlit app (ADR-0004, *Technology*)
- **Amends:** ADR-0006 (sections 4 and 6: serving contract and public demo)

## Context

Milestone 6 of Phase 3 planned to point the Streamlit app at the S3 serving layer and
publish it on Streamlit Community Cloud with a read-only IAM key. That would have
shipped a demo, but Streamlit limits the app as software:

- every interaction reruns the whole script, and the map loses its view when data
  refreshes (the reason ADR-0004 gave for moving to MapLibre later);
- the state of a view (window, filters, selected story) cannot live in a shareable URL;
- the public demo needs a long-lived AWS key stored on a third-party platform.

The data has a simple shape: read-only, the same for every visitor, recomputed once an
hour, and a few megabytes per page once it is cut to what each page shows.

## Decision

A static single-page app (React, TypeScript and Vite, in `web/`) served by CloudFront. The
browser reads the Parquet files of the serving layer directly. Streamlit is retired.

### A static site rather than an API

| Option | Assessment |
|---|---|
| FastAPI on Lambda behind a Function URL or API Gateway | A request path in front of data that changes once an hour. It brings cold starts, per-request cost and more attack surface, and it competes with the pipeline for the account's 10 concurrent Lambda executions. Caching its responses would amount to precomputing them. |
| Streamlit Community Cloud | The original plan: a long-lived key outside AWS, and the limits above. |
| **Static site and CDN** | The files are already precomputed. No server and no credentials in the read path; edges cache what every visitor shares. |

A backend comes back in Phase 4, when streaming needs to push updates to the map.

### Serving contract v2 (`serving/contract.py`)

- **Both exports write the same layout.** DuckDB locally and Athena `UNLOAD` in AWS write
  `runs/<run_id>/<table>/[column=value/]*.parquet`. Each export then rewrites
  `_manifest.json` (`version: 2`) to point at its run and keeps the last three runs.
- **The manifest lists every file**, with its row count and partition, because a browser
  cannot list S3.
- **Web-shaped dbt views** (`transform/models/serving/`, materialized as views, so they
  cost nothing until exported):
  - `srv_map_points` holds the columns the map draws, partitioned by the UTC day of
    `last_seen`, so the map downloads only the days its window touches.
  - `srv_story_details` and `srv_story_events` hold the rest. They are split into 64 shards
    by the first two hex digits of `story_id`, so opening a story downloads one shard. The
    formula exists twice, in the dbt macro `story_shard` and in `web/src/data/shard.ts`,
    and a test checks the export against it.
  - `srv_country_top_stories` holds the three stories behind each country's score, so the
    index page no longer loads every story.
- **Parquet in the browser** uses hyparquet with `fzstd`. Both exports write ZSTD only;
  the generic decoder bundle (Brotli, GZIP, LZ4) added 72 KB gzipped for nothing.
  DuckDB writes timestamps as INT64 and Athena as INT96; both decode to the same epoch
  milliseconds, which unit tests check on both encodings.

### Front end

- **Stack:** React 19 with strict TypeScript.
  - **react-router** keeps filters and the selected story in the URL.
  - **TanStack Query** polls the manifest every 60 seconds and caches files by path,
    which never changes content.
- **The news map** uses MapLibre GL over CARTO's keyless basemaps.
  - Stories are drawn as a circle layer, with hover and selection through feature state,
    plus a heatmap view.
  - New data replaces the sources without touching the camera.
- **Charts and choropleths** use Observable Plot, with Natural Earth 1:110m shapes
  (`world-atlas`).
- **Colour** follows the validated palette of ADR-0004: three categorical colours plus
  grey. Dark mode flips the anchor of the sequential ramp, so low values recede into the
  dark surface.

### Hosting (`infra/terraform/platform/web.tf`)

- **One CloudFront distribution reads two private buckets** through origin access control:
  - the default behaviour reads the web build bucket;
  - `/serving/_manifest.json` and `/serving/runs/*` read the lake bucket;
  - the lake's bucket policy lets CloudFront read `serving/*` and nothing else.
- **The app fetches `/serving/...` from its own origin.** That needs no CORS, and the
  bucket names, which contain the account number, never appear in a public URL.
- **Caching:**
  - the manifest stays 60 seconds at the edge and is revalidated by browsers (`no-cache`);
  - run files are immutable (`max-age` of a year);
  - `index.html` is `no-cache`, and hashed assets are immutable.
- **A CloudFront Function** rewrites paths without a file extension to `/index.html` for
  the client-side routes.
- **Security headers:**
  - a Content-Security-Policy based on `default-src 'self'`;
  - images from any HTTPS news outlet;
  - CARTO in `connect-src`;
  - `blob:` workers for MapLibre;
  - inline styles, which Plot needs;
  - HSTS, `nosniff`, `frame-ancestors 'none'` and DENY framing, and a referrer policy.
- **`make web-deploy`** uploads the hashed assets first, then `index.html`, then deletes
  stale assets. A tab still running the previous build reloads once if a chunk it asks
  for is gone.

### Quality

- **The web app's checks run in CI:** ESLint (strict, type-checked rules), the TypeScript
  compiler, Prettier, and Vitest unit tests.
  - The unit tests cover URL filters, the spiral layout, shards, the manifest, Parquet on
    both encodings, the dashboard arithmetic and formatting.
  - Playwright smoke tests load a production build reading the fixture export, with the
    basemap off so nothing reaches the network.
- **`tests/test_pipeline_e2e.py`** keeps the Python end-to-end path that the Streamlit
  test used to cover: fixtures, then a full and an incremental `dbt build`, then the
  export.

## Measured (local build, real data)

| What | Size |
|---|---|
| App shell (React, router, query, Parquet reader) | 118 KB gzipped |
| Map page chunk (MapLibre) | 307 KB gzipped |
| Charts chunk (Plot, d3) | 134 KB gzipped |
| Data for the map's default view (24 hours) | 1.3 MB |
| Data for opening a story (one shard of details and events) | 0.56 MB |
| The whole `map_stories` export the Streamlit app loaded | 22 MB |

## Consequences

- ✅ No server and no credentials in the read path. CloudFront's always-free tier covers
  1 TB and 10 million requests a month.
- ✅ The map keeps its view when data refreshes, and every view is a link.
- ✅ The same files are read locally (`make web-dev` serves `data/serving`) and in AWS.
- ⚠️ Two toolchains, Python and Node, both in CI.
- ⚠️ The basemap depends on CARTO's keyless service. Without it the map still draws the
  stories, on a plain background.
- ⚠️ Visitors download the data, so every page has to stay cut to what it shows. A new
  table goes into `SERVING_TABLES` and is shaped for the browser first.
- ⚠️ Pay-as-you-go CloudFront has no hard cap. Traffic beyond the free tier would be billed,
  and AWS Budgets alerts on it.
