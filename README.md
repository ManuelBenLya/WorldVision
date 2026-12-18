# WorldVision 🌍

> An observatory of world events (protests, conflicts, agreements, crises) built on open data. An end-to-end **Data Engineering** project: ingestion, lake, dbt modelling, orchestration, data quality and a serverless cloud deployment on AWS; AI comes next.

**Business question:** *which countries are destabilizing this week, and why?*

**Where it stands:** v1 answers a narrower question, *whose news is unusual this week
compared with its own normal, and why*. Backtested against UCDP, it is **not** a reliable
detector of rising violence ([results](#instability-index-experimental)).

**Live demo:** <https://d32z3g75q7i860.cloudfront.net>, updated every hour from AWS.

---

## Architecture (local batch)

**What you can see:** a **world news map**, near real time (≤ 15-30 min delay), drawn on
a dark globe that turns slowly while idle. Each point is a story (syndicated articles are
grouped). An LLM (gpt-oss-120b on Amazon Bedrock) reads every headline for its news type
(conflict, protest, cooperation, politics, economy, sport…) and the country where it
happens. The story sits on an event of the article in that country: on a fresh labelled
day the point was in the headline's country for 92% of the stories, against 82% for
GDELT's own geolocation. Conflict, protest and cooperation are coloured only when the
actors of the story's events confirm them; the other types are grey and named
([ADR-0008](docs/adr/0008-story-colours-from-headline-and-actors.md),
[ADR-0009](docs/adr/0009-map-story-classifier-comparison.md),
[ADR-0011](docs/adr/0011-news-types-and-places-from-headlines.md)). Hovering a point
sends ripples across the surface, and clicking it shows its image, headline, actors,
place and the extracted CAMEO events. Filters by time window, news type, country,
importance and text; a top ten under the map follows them. A story's importance is how
many different headlines tell it, with a bonus for countries with less news, so the
country with the most English-language coverage does not fill the map
([ADR-0004](docs/adr/0004-serving-layer-and-news-map.md), amendment). The **dashboard** counts
those stories by news type and country, kept day by day: stories per type, a choropleth and
a ranking of countries (by count, or by a type's share of each country's news) and daily
trends per type. The **instability index** page ranks countries by how unusual
their week is, with the pillars, trend and stories behind each score, and its history since
February 2026: lines for the top countries of a continent or any continents and countries side
by side, or a heatmap of every scored country by day. **Ask the news** opens a chat beside
the map: a question in any language gets an answer from the week's headlines, written by
an LLM (Kimi K3.1 on Bedrock) that cites one story per point, and a citation flies the
globe to that story. Five example questions are answered every Monday; a visitor can ask 3
questions a day ([ADR-0014](docs/adr/0014-news-chat.md)).

```mermaid
flowchart LR
    subgraph Sources
        G[GDELT 2.0 Events<br/>every 15 min]
        K[GDELT GKG<br/>headlines and images]
        R[GeoNames + CAMEO<br/>reference]
        W[World Bank<br/>population, stability]
        U[UCDP<br/>conflict deaths]
    end
    subgraph Ingestion [Python · ingestion/]
        I[worldvision gdelt · worldbank · ucdp]
    end
    subgraph Lake [data/lake · Parquet]
        B[(bronze/gdelt_events · gdelt_gkg<br/>worldbank_indicators · ucdp_ged)]
    end
    subgraph Warehouse [DuckDB · dbt]
        S[staging<br/>typing + renaming]
        INT[intermediate<br/>FIPS→ISO-3]
        M[marts<br/>fct_events · dims · aggregates<br/>mart_map_stories<br/>mart_country_instability]
    end
    SV[(data/serving<br/>runs + manifest)]
    APP[Web app · React<br/>map · dashboard · index]
    A{{Airflow 3<br/>15 min · monthly}}
    G --> I
    K --> I
    W --> I
    U --> I
    I --> B --> S --> INT --> M --> SV --> APP
    R -->|seeds| S
    A -.orchestrates.-> I
    A -.orchestrates.-> S
    A -.orchestrates.-> SV
```

| Layer | Medallion | Where | Content |
|---|---|---|---|
| Source | — | `data/lake/bronze/` | Source values kept as **text** + lineage columns; GDELT: one Parquet per 15-min slot |
| Staging | silver | `transform/models/staging` | snake_case renaming, typing with `try_cast` |
| Intermediate | silver | `transform/models/intermediate` | Reusable logic (e.g. FIPS → ISO-3 mapping) |
| Marts | gold | `transform/models/marts` | Star schema: `fct_events`, `dim_country`, `dim_event_type`, `dim_date`, `agg_country_daily_events`; map: `mart_map_stories`, `mart_map_story_events`; dashboard: `agg_country_daily_news`; index: `mart_country_instability` |
| Serving | — | `data/serving/runs/<run>/` | Parquet runs behind a manifest that lists their files, read by the web app in the browser (DuckDB allows a single writer) |

### In AWS (Phase 3)

The same code runs serverless ([ADR-0006](docs/adr/0006-aws-serverless-lakehouse.md)), and
the web app is a static site on CloudFront ([ADR-0007](docs/adr/0007-static-web-front-end.md)):
no server and no credentials sit between a visitor and the data. The one exception is the
news chat, a Lambda function behind CloudFront's `/api/*` with its limits in DynamoDB
([ADR-0014](docs/adr/0014-news-chat.md)).

```mermaid
flowchart LR
    EB{{EventBridge Scheduler}} --> LI[Lambda ingest<br/>every 15 min]
    EB --> LT[Lambda transform<br/>hourly · daily build]
    LI --> BR[(S3 lake<br/>bronze)]
    BR --> AT[Athena + Glue<br/>dbt · Iceberg]
    LT -.runs.-> AT
    AT -->|UNLOAD| SR[(S3 lake<br/>serving runs + manifest)]
    WB[(S3<br/>web build)] --> CF[CloudFront<br/>origin access control]
    SR --> CF --> BW[Browser<br/>React · MapLibre · Plot]
    SR -.ask/ stories.-> LA[Lambda ask<br/>news chat]
    LA <--> DB[(DynamoDB<br/>limits)]
    LA <-->|/api/*| CF
```

**Running cost:** about $15 a month, paid from the free plan's credits. It is mostly S3
requests and Athena scans; Lambda, CloudFront and the Glue catalog stay within the Always Free
quotas. Reading the map's headlines adds about $9 a month of Bedrock. Measured in Cost Explorer ([ADR-0006](docs/adr/0006-aws-serverless-lakehouse.md)).
The news chat adds at most $5 a month of visitors' questions (and $1 a day), hard caps,
and about $1.40 a month of weekly examples ([ADR-0014](docs/adr/0014-news-chat.md)).

## Screenshots

![Live news map on a dark globe, with the detail panel of a story](docs/images/live-map.png)

![Dashboard: stories by news type, top countries, a choropleth and daily trends per type](docs/images/dashboard.png)

![Instability index: escalation ranking, world map and the detail of one country](docs/images/instability.png)

## Instability index (experimental)

Each country gets, every day, over the previous 7 days:

- **Escalation** (0–100): conflict, protest and sentiment signals against the country's own
  previous 12 weeks, so heavily covered countries do not lead by default.
- **Baseline risk** (0–100): UCDP deaths per capita and World Bank political stability.
- **Instability**: the average of both.

Scores cover complete days only: the daily build leaves out the day in progress.

Backtest, February to October 2026 (`make validate`,
[methodology and full results](docs/index-methodology.md)):

| Question | Result |
|---|---|
| Does escalation move with UCDP deaths? | **No** (Spearman 0.08) |
| Are flare-ups of violence detected? | Partly: 46 % of 35, against 19 % by chance |
| Does the weekly top 10 anticipate them? | **No**: 6 %, against 5 % by chance |
| Is the coverage bias removed? | Yes: the United States goes from 1st by volume to 82nd |
| Is it stable to its weights? | Yes (Kendall's tau ≥ 0.92) |

The definitions were fixed before running it and no parameter was changed afterwards.
Improving the formula is left for a v2, to be tested on data not used here.

## Getting started

Requirements: Python ≥ 3.12, Node 26 (web app), Docker (Airflow only), `make`.

```bash
cp .env.example .env
make setup                 # venv + dependencies + dbt deps
make backfill DAYS=90      # 90 days of GDELT events (≈ 800 MB, a few minutes)
make sources               # World Bank and UCDP (required by dbt-build)
make backfill-gkg          # 7 days of GKG: headlines and images (≈ 4.7 GB download → 300 MB)
make dbt-build             # seeds + models + tests in DuckDB + export to data/serving
make web-setup             # web app dependencies (npm ci)
make web-dev               # map, dashboard and index at http://localhost:5173
make validate              # backtest of the index against UCDP
make test                  # tests (unit + end-to-end integration on fixtures)
make ci                    # lint, tests, dbt build and the web app checks on an isolated .ci-data/ directory
```

The index needs at least 9 weeks of events; the backtest used a year (`DAYS=365`, about
3 GB of Parquet and a 7 GB warehouse). Load that much history with Airflow stopped.

Explore the result:

```bash
.venv/bin/python -c "import duckdb; print(duckdb.connect('data/warehouse/worldvision.duckdb', read_only=True).sql('select * from marts.agg_country_daily_events order by protest_events desc limit 10'))"
```

Orchestration with Airflow (optional in this phase):

```bash
make up        # Postgres (+pgvector) and Airflow 3 at http://localhost:8080
make down
```

## Layout

```
ingestion/          Python connectors (GDELT, World Bank, UCDP, reference) + `worldvision` CLI
enrichment/         LLM labels and story groups on Bedrock, between the two dbt passes
ask/                the news chat: router, search, answer and its HTTP API (Lambda)
serving/            exports the serving tables as runs behind a manifest (serving/contract.py)
web/                React + TypeScript app: news map (MapLibre GL), dashboard and index (Observable Plot)
validation/         backtest of the index against UCDP, engine parity, map colours against labels, the chat's model test
transform/          dbt project (staging → intermediate → marts, tests, seeds)
orchestration/      Airflow DAGs + Dockerfile
infra/              Postgres init; Terraform for AWS (lake, Athena, Lambda pipeline, CloudFront)
docs/adr/           architecture decision records
docs/data-quality.md  log of data problems found and how they were solved
tests/              pytest + fixtures
```

## Architecture decisions

- [ADR-0001](docs/adr/0001-local-first-duckdb-dbt.md) · Local-first with DuckDB + dbt
- [ADR-0002](docs/adr/0002-source-faithful-bronze.md) · Source-faithful bronze (all text, one Parquet per slot)
- [ADR-0003](docs/adr/0003-airflow-as-orchestrator.md) · Airflow 3 as orchestrator
- [ADR-0004](docs/adr/0004-serving-layer-and-news-map.md) · Parquet serving layer and news map design
- [ADR-0005](docs/adr/0005-instability-index.md) · Country instability index v1: sources and design ([methodology](docs/index-methodology.md))
- [ADR-0006](docs/adr/0006-aws-serverless-lakehouse.md) · Phase 3 on AWS: a serverless lakehouse within the free plan
- [ADR-0007](docs/adr/0007-static-web-front-end.md) · A static web front end on CloudFront (replaces Streamlit)
- [ADR-0008](docs/adr/0008-story-colours-from-headline-and-actors.md) · A map story takes a colour only when its headline and its actors agree
- [ADR-0009](docs/adr/0009-map-story-classifier-comparison.md) · An LLM, not a word list, should read map headlines
- [ADR-0010](docs/adr/0010-no-streaming-phase.md) · No streaming phase: its cost buys nothing the map needs
- [ADR-0011](docs/adr/0011-news-types-and-places-from-headlines.md) · The LLM reads each map headline for its news type and its place
- [ADR-0012](docs/adr/0012-group-same-event-stories.md) · Stories about the same event are one point, grouped by headline vectors
- [ADR-0013](docs/adr/0013-no-llm-country-summaries.md) · No LLM summaries of a country's week: they add what the headlines do not say (rejected)
- [ADR-0014](docs/adr/0014-news-chat.md) · A public news chat: Kimi K3.1 answers from the week's headlines, within fixed limits

## Roadmap

- [x] **Phase 0** · Repo, environment, Docker Compose, CI, ADRs
- [x] **Phase 1** · Local batch MVP: GDELT (Events + GKG) → Parquet → DuckDB → dbt → Airflow → serving layer → Streamlit (map + dashboard)
- [x] **Phase 2** · Instability index v1 on GDELT + UCDP + World Bank, backtested; experimental ([ADR-0005](docs/adr/0005-instability-index.md))
  - v2: a formula that tracks violence, tested on data from November 2026 on
  - v1.1: ACLED and ReliefWeb; news in other languages (GDELT translation feed), on the map first, starting with Spanish
- [x] **Phase 3** · Migration to AWS within the free plan: S3, Athena, Lambda, Terraform ([ADR-0006](docs/adr/0006-aws-serverless-lakehouse.md)); public demo as a static web app on CloudFront ([ADR-0007](docs/adr/0007-static-web-front-end.md))
- ~~**Phase 4** · Streaming (Redpanda, Spark Structured Streaming, ClickHouse) + updates pushed to the web map~~ · dropped: it would multiply the running cost by more than ten for a map at most an hour fresher ([ADR-0010](docs/adr/0010-no-streaming-phase.md))
- [x] **Phase 5** · NLP/AI on Bedrock, in batch inside the hourly pipeline: an LLM reads the map's headlines, embeddings group them, and a chat answers from them, each step measured on blind-labelled data before it shipped ([ADR-0009](docs/adr/0009-map-story-classifier-comparison.md))
  - each headline's news type and place, read by an LLM, down to the city it names, looked up in GeoNames and Natural Earth ([ADR-0011](docs/adr/0011-news-types-and-places-from-headlines.md)); stories about the same event grouped by headline embeddings ([ADR-0012](docs/adr/0012-group-same-event-stories.md))
  - ~~LLM summaries of each top country's week~~ · rejected: 81% of their sentences were fully supported by the headlines they cite, against the 95% set before measuring ([ADR-0013](docs/adr/0013-no-llm-country-summaries.md))
  - a public chat over the week's news: of 5 models, only Kimi K3.1 passed the test set before measuring (100% of 258 sentences supported by the headlines they cite), at $0.066 an answer, so it is bounded to 3 questions per visitor and $1 a day ([ADR-0014](docs/adr/0014-news-chat.md))
  - ~~own NER, pgvector~~ · dropped: GDELT's GKG already names each article's people and organizations, and the vectors stay in the lake instead of a database (at least $13 a month in AWS)
  - measured cost: $15.90 of AWS usage from 1 to 17 December, experiments included, all within the free plan's credits; about $0.7 a day before the chat, which adds at most $5 a month of visitors' questions and about $1.40 a month of weekly examples
- [ ] **Phase 6** · Polish and publication

## Sources and licences

- The code is under the [MIT licence](LICENSE); the data keeps its sources' licences, below.
- [GDELT Project](https://www.gdeltproject.org/): open data, free to use with attribution.
- Map images are **not stored**: they load from the original outlet publishing the story.
- Basemap: [CARTO](https://carto.com/attributions) styles with [OpenStreetMap](https://www.openstreetmap.org/copyright) data.
- Country shapes: [Natural Earth](https://www.naturalearthdata.com/) 1:110m (public domain), via `world-atlas`;
  the map's point for each country, and for each state or province a headline names, is
  Natural Earth's 1:10m label point.
- [GeoNames](https://www.geonames.org/) (CC BY 4.0): ISO / FIPS country codes, and the
  cities of 1,000 people or more where the map places a story whose headline names one.
- CAMEO codes published by GDELT.
- [UCDP](https://ucdp.uu.se/) Georeferenced Event Dataset, final and candidate (CC BY 4.0).
- [World Bank](https://data.worldbank.org/) indicators (CC BY 4.0).
