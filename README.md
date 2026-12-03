# WorldVision 🌍

> An observatory of world events (protests, conflicts, agreements, crises) built on open data. An end-to-end **Data Engineering** project: ingestion, lake, dbt modelling, orchestration, data quality and, in upcoming phases, cloud, streaming and AI.

**Business question:** *which countries are destabilizing this week, and why?*

---

## Architecture (current phase: v0.1, local batch)

**What you can see:** a **world news map**, near real time (≤ 15-30 min delay). Each point
is a story (syndicated articles are grouped); clicking it shows its image, headline,
actors, place and the extracted CAMEO events. Filters by time window, category, country,
importance and text. There is also a **dashboard** with a choropleth map, a country
ranking and daily trends.

```mermaid
flowchart LR
    subgraph Sources
        G[GDELT 2.0 Events<br/>every 15 min]
        K[GDELT GKG<br/>headlines and images]
        R[GeoNames + CAMEO<br/>reference]
    end
    subgraph Ingestion [Python · ingestion/]
        I[worldvision gdelt backfill / latest]
    end
    subgraph Lake [data/lake · Parquet]
        B[(bronze/gdelt_events<br/>bronze/gdelt_gkg)]
    end
    subgraph Warehouse [DuckDB · dbt]
        S[staging<br/>typing + renaming]
        INT[intermediate<br/>FIPS→ISO-3]
        M[marts<br/>fct_events · dims · aggregates<br/>mart_map_stories]
    end
    SV[(data/serving<br/>atomic Parquet)]
    APP[Streamlit<br/>map + dashboard]
    A{{Airflow 3<br/>every 15 min}}
    G --> I
    K --> I
    I --> B --> S --> INT --> M --> SV --> APP
    R -->|seeds| S
    A -.orchestrates.-> I
    A -.orchestrates.-> S
    A -.orchestrates.-> SV
```

| Layer | Medallion | Where | Content |
|---|---|---|---|
| Source | — | `data/lake/bronze/gdelt_events/` | One Parquet per 15-min slot, **all text**, + lineage columns |
| Staging | silver | `transform/models/staging` | snake_case renaming, typing with `try_cast` |
| Intermediate | silver | `transform/models/intermediate` | Reusable logic (e.g. FIPS → ISO-3 mapping) |
| Marts | gold | `transform/models/marts` | Star schema: `fct_events`, `dim_country`, `dim_event_type`, `dim_date`, `agg_country_daily_events`; map: `mart_map_stories`, `mart_map_story_events` |
| Serving | — | `data/serving/*.parquet` | Atomic mart snapshots read by the app (DuckDB allows a single writer) |

## Screenshots

![Live news map with the detail panel of a story](docs/images/live-map.png)

![Dashboard with the protest choropleth, country ranking and daily trend](docs/images/dashboard.png)

## Getting started

Requirements: Python ≥ 3.12, Docker (Airflow only), `make`.

```bash
cp .env.example .env
make setup                 # venv + dependencies + dbt deps
make backfill DAYS=90      # 90 days of GDELT events (≈ 800 MB, a few minutes)
make backfill-gkg          # 7 days of GKG: headlines and images (≈ 4.7 GB download → 300 MB)
make dbt-build             # seeds + models + tests in DuckDB + export to data/serving
make app                   # map and dashboard at http://localhost:8501
make test                  # tests (unit + end-to-end integration on fixtures)
make ci                    # lint, tests and dbt build on an isolated .ci-data/ directory
```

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
ingestion/          Python connectors (GDELT Events/GKG, reference) + `worldvision` CLI
serving/            exports the marts to data/serving (serving layer)
app/                Streamlit: live map (pydeck) and dashboard (plotly)
transform/          dbt project (staging → intermediate → marts, tests, seeds)
orchestration/      Airflow DAGs + Dockerfile
infra/              infrastructure scripts (Postgres; Terraform in phase 3)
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

## Roadmap

- [x] **Phase 0** · Repo, environment, Docker Compose, CI, ADRs
- [x] **Phase 1** · Local batch MVP: GDELT (Events + GKG) → Parquet → DuckDB → dbt → Airflow → serving layer → Streamlit (map + dashboard)
- [ ] **Phase 2** · Instability index v1 on GDELT + UCDP + World Bank (in progress, [ADR-0005](docs/adr/0005-instability-index.md))
  - v1.1: ACLED and ReliefWeb; news in other languages (GDELT translation feed), on the map first, starting with Spanish
- [ ] **Phase 3** · Migration to GCP (GCS, BigQuery, Terraform)
- [ ] **Phase 4** · Streaming (Redpanda, Spark Structured Streaming, ClickHouse) + live map with FastAPI + MapLibre GL
- [ ] **Phase 5** · NLP/AI (NER, embeddings, pgvector, RAG)
- [ ] **Phase 6** · Polish and publication

## Sources and licences

- [GDELT Project](https://www.gdeltproject.org/): open data, free to use with attribution.
- Map images are **not stored**: they load from the original outlet publishing the story.
- [GeoNames](https://www.geonames.org/) (CC BY 4.0): ISO / FIPS country codes.
- CAMEO codes published by GDELT.
- [UCDP](https://ucdp.uu.se/) Georeferenced Event Dataset, final and candidate (CC BY 4.0).
- [World Bank](https://data.worldbank.org/) indicators (CC BY 4.0).
