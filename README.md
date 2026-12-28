# WorldVision 🌍

> An observatory of world events built on open data: GDELT's news every 15 minutes, UCDP
> and the World Bank. An end-to-end **Data Engineering** project: ingestion, a lakehouse on
> S3 with **Apache Iceberg** tables in the Glue Data Catalog, one dbt project on two engines
> (DuckDB locally, Athena in AWS), orchestration, data quality, a serverless deployment on
> AWS, and an LLM layer on Amazon Bedrock that reads every headline.

**Live demo:** <https://d32z3g75q7i860.cloudfront.net>, updated every hour. It runs on
AWS's free plan, which ends in April 2027; the screenshots below show it after that.

![The news map's globe turning, with ripples where the pointer meets a story](docs/images/globe.gif)

**Business question:** *which countries are destabilizing this week, and why?*

**Where it stands:** the Violence risk page answers two narrower questions, on separate
lists ([results](#violence-risk-and-unusual-news)):

- *Where is deadly violence likely this month or the next?* A probability from recorded
  deaths, not from the news. It passed a test whose rules were set beforehand, but it
  seldom sees a new conflict coming.
- *Whose news is unusual this week, compared with its own normal, and why?* Backtested
  against UCDP, this is **not** a reliable detector of rising violence, and a blind test
  did not show that it finds unusual weeks: it is experimental.

---

## What you can see

- **A world news map**, 15 to 75 minutes behind the news, on a dark globe that turns slowly
  while idle. Each point is a story: the headlines about one event, grouped by
  their embeddings ([ADR-0012](docs/adr/0012-group-same-event-stories.md)). An LLM
  (gpt-oss-120b on Bedrock) reads every headline for its news type and where it happens,
  down to the city it names ([ADR-0011](docs/adr/0011-news-types-and-places-from-headlines.md)).
  The map opens coloured by topic (politics, economy and culture, or the ones the reader
  picks); a second view colours conflict, protest and cooperation, only when the actors of
  the story's events confirm them
  ([ADR-0008](docs/adr/0008-story-colours-from-headline-and-actors.md)).
  Clicking a point shows its image, headlines, actors, place and the extracted CAMEO
  events. The map and the top ten under it can be filtered by time window, news type,
  country and text. A story's importance is how many different headlines tell it, with a
  bonus for countries with less news, so the country with the most English-language
  coverage does not fill the map ([ADR-0004](docs/adr/0004-serving-layer-and-news-map.md)).
- **Ask the news**, a chat beside the map: a question in any language gets an answer from
  the week's headlines, written by Kimi K3.1 on Bedrock, citing one story per point; a
  citation flies the globe to its story. Asked for its opinion ("how do you see the
  world?"), it gives the headlines and says that they cannot settle it. Five example
  questions are answered every Monday; a visitor can ask 3 questions a day
  ([ADR-0014](docs/adr/0014-news-chat.md), [how it answers](#how-the-news-chat-answers)).
- **Violence risk** opens with where deadly violence is most likely; a second list,
  experimental, ranks the countries whose news is unusual this week. The list, a map to move and
  zoom and the history follow the same choice, for the world or one region. The map can add
  the latest conflict and protest stories and, for the second list, colour the countries by one
  part of the score (conflict, protests or sentiment). Each country shows the facts and stories
  behind its score, and the history is drawn as lines or as a heatmap.
- **The dashboard** counts the stories by news type and country, kept day by day.
- **On a phone** the globe fills the screen, with the stories in a sheet over it and the
  pages in a bar at the bottom. Clock times are shown in the reader's time zone, and days in
  UTC, as the data counts them.

![Live news map: a story placed at the city its headline names, with its detail panel (outlet images blurred here)](docs/images/live-map.png)

![Ask the news: an answer whose numbered citations are marked on the globe](docs/images/ask.png)

![Violence risk: where deadly violence is most likely, as a list and on a map](docs/images/instability.png)

![Escalation history: a heatmap of how unusual each country's news was, day by day](docs/images/instability-history.png)

![Dashboard: stories by news type and the top countries](docs/images/dashboard.png)

## What was measured

Each step that changes what a visitor is told was measured, on headlines labelled blind or on
the deaths UCDP records. The choice of the model that reads the headlines, the chat, the
summaries and the index scores had their criteria or definitions written before measuring. The
rules for places and for grouping were set on the sample itself: their rows say so. The
labeller was Claude, a single annotator: the ADRs say where that falls short.

| Question | Result | |
|---|---|---|
| Is a story's point in the country its headline names? | 92% with the LLM's reading, against 82% for GDELT's own geolocation (202 stories of a fresh day) | [ADR-0011](docs/adr/0011-news-types-and-places-from-headlines.md) |
| ... and at the city it names? | 77% within the place, against 60% before the headline's city was used (103 headlines that name one). Optimistic: two rules were added after reading this sample's errors | [ADR-0011](docs/adr/0011-news-types-and-places-from-headlines.md) |
| Is a coloured dot (conflict, protest, cooperation) right? | 59% with the LLM and the actor test, against 50% for a word list (fresh day); 67% on that same day with the prompt now in use | [ADR-0011](docs/adr/0011-news-types-and-places-from-headlines.md) |
| Are the headlines grouped into one point about the same event? | 87% of the pairs are and 3% are different events, on the sample that set the threshold. On another day, 87 of 90 were and none was different | [ADR-0012](docs/adr/0012-group-same-event-stories.md) |
| Does the chat say only what its cited headlines say? | 100% of 258 sentences with Kimi K3.1; the other 4 models failed | [ADR-0014](docs/adr/0014-news-chat.md) |
| Does the chat take broad questions about the world, and refuse what is not news? | 13 of 13 taken (10 before its router was corrected) and 11 of 11 refused | [ADR-0014](docs/adr/0014-news-chat.md) |
| Can an LLM summarize a country's week faithfully? | No: 81% of sentences fully supported, against 95% required, so it was not shipped | [ADR-0013](docs/adr/0013-no-llm-country-summaries.md) |
| Can recorded deaths say where deadly violence is likely? | Yes: 90% of the country-months marked were violent and 89% of the violent ones were marked, against 80% required (2024 and 2025) | [ADR-0015](docs/adr/0015-violence-risk.md) |
| Does unusual news track violence? | No: Spearman 0.08 against UCDP deaths, so it is presented as unusual news, not violence | [ADR-0005](docs/adr/0005-instability-index.md) |
| Does a high escalation score mean an unusual week? | Not shown: 51% of the weeks with a high score were, against 36% with a normal one; the test asked for 80% | [Results](validation/escalation/RESULTS.md) |
| Can deaths and news together predict a flare-up of violence? | No: 48% detected and 18% of the alerts right, against 60% and 25% required (development, 2021 to 2023), so it was dropped | [ADR-0015](docs/adr/0015-violence-risk.md) |
| Is streaming worth it? | No, by its estimated cost: about $68 a month, more than ten times the $6 the pipeline cost then, for a map at most an hour fresher, so it was dropped | [ADR-0010](docs/adr/0010-no-streaming-phase.md) |

Data problems found along the way, and how they were solved, are logged in
[docs/data-quality.md](docs/data-quality.md).

## Architecture

### In AWS (live)

The same code runs serverless ([ADR-0006](docs/adr/0006-aws-serverless-lakehouse.md)), and
the web app is a static site on CloudFront ([ADR-0007](docs/adr/0007-static-web-front-end.md)):
no server and no credentials sit between a visitor and the data. The one exception is the
news chat, a Lambda function behind CloudFront's `/api/*` with its limits in DynamoDB
([ADR-0014](docs/adr/0014-news-chat.md)).

The data is a lakehouse on S3. The raw files stay in Parquet, dbt builds **Apache Iceberg**
tables from them, the **Glue Data Catalog** lists both, and **Athena** runs the SQL. Iceberg
is what lets Athena update rows: the hourly runs `MERGE` the latest events instead of
rebuilding the table. It also skips the files a query does not need, which matters because
Athena bills by the data it reads, and a nightly `OPTIMIZE` and `VACUUM` compact the merged
tables.

![WorldVision on AWS: EventBridge, the pipeline's Lambda functions, the lakehouse on S3 with Iceberg tables, Glue and Athena, Bedrock, the news chat and CloudFront](docs/diagrams/aws.png)

**Running cost**, paid from the free plan's credits:

| | Cost |
|---|---|
| Measured, 1 to 26 December 2026, experiments included | $27.24 of usage |
| A day of the running system | about $0.80 without the chat (19 to 26 December): S3 $0.36, Athena $0.21 and Bedrock $0.24, to read the 8,000 to 17,000 new headlines of a day; Lambda, CloudFront and the Glue catalog stay within the Always Free quotas |
| The news chat | at most $5 a month of visitors' questions (and $1 a day), and about $1.40 a month of weekly examples ([ADR-0014](docs/adr/0014-news-chat.md)) |

### How the news chat answers

Retrieval-augmented generation over the week's headlines: gpt-oss-120b turns the question
into a search, the code finds up to 20 stories (Titan vectors made every hour), Kimi K3.1
answers only from them, and the code checks that every point cites one of them before the
visitor sees it. The code cannot check that a point is true to its story: that is what the
test measured, and the model was chosen by it before the chat went live ([ADR-0014](docs/adr/0014-news-chat.md)).

![How the news chat answers: limits, router, retrieval, answer, check and the globe, with the hourly index and the model test](docs/diagrams/chat.png)

### Locally (DuckDB and Airflow)

The same dbt project builds on DuckDB, with Airflow every 15 minutes
([ADR-0001](docs/adr/0001-local-first-duckdb-dbt.md),
[ADR-0003](docs/adr/0003-airflow-as-orchestrator.md)). The LLM steps call Bedrock from the
laptop, by hand rather than in the DAG (`worldvision headlines classify`,
`worldvision stories group`): the AWS pipeline already labels the same headlines.

![WorldVision locally: Airflow and Postgres in Docker Compose, the lake, dbt and DuckDB on disk, the CLI, the checks and the web app](docs/diagrams/local.png)

| Layer | Medallion | Where | Content |
|---|---|---|---|
| Source | bronze | `data/lake/bronze/` | Source values kept as **text** + lineage columns; GDELT: one Parquet per 15-min slot |
| Staging | silver | `transform/models/staging` | snake_case renaming, typing with `try_cast` |
| Intermediate | silver | `transform/models/intermediate` | Reusable logic (e.g. FIPS → ISO-3 mapping) |
| Marts | gold | `transform/models/marts` | Star schema: `fct_events`, `dim_country`, `dim_event_type`, `dim_date`, `agg_country_daily_events`; map: `mart_map_stories`, `mart_map_story_headlines`, `mart_map_story_events`; dashboard: `agg_country_daily_news`; index: `mart_country_instability`, `mart_country_violence_risk`, `mart_country_violence_articles` |
| Serving | — | `data/serving/runs/<run>/` | Parquet runs behind a manifest that lists their files, read by the web app in the browser (DuckDB allows a single writer) |

## Violence risk and unusual news

Each country has three scores. Two are updated every day, for complete days only:

- **Escalation** (0–100, experimental): conflict, protest and sentiment in the news of the
  last 7 days, against the country's own previous 12 weeks, so heavily covered countries do
  not lead by default.
- **Baseline risk** (0–100): UCDP deaths per capita over the last 365 days and World Bank
  political stability.

The third is updated once a month and uses no news:

- **Violence risk** (a probability): at least 25 deaths in organised violence this month or
  the next, from the UCDP deaths of the last 3 and 12 published months and World Bank
  stability ([ADR-0015](docs/adr/0015-violence-risk.md)).

What each score weighs:

| Score | Weights | Where they come from |
|---|---|---|
| Escalation | Conflict 45%, protest 30%, sentiment 25% | Judgement |
| Baseline risk | Deaths per capita 60%, political stability 40% | Judgement |
| Violence risk | The formula below | Fitted on 207 countries, January 2012 to November 2023 |

```text
ln(p / (1 − p)) = −6.6009 + 0.5657 · ln(1 + deaths in 3 months)
                          + 0.6692 · ln(1 + deaths in 12 months)
                          − 0.6231 · political stability
```

Here *p* is the probability. These weights are not shares and do not add up to 100%: more
deaths raise the risk, and more stability lowers it. The
[methodology](docs/index-methodology.md) has every formula in full.

**Violence risk passed a test** whose rules were set beforehand, run once on 2024 and 2025.
Counting each country and month as one case, and marking those at 50% or more:

- 90% of the cases it marked were violent, and it marked 89% of the violent ones.
- It seldom sees a new conflict coming: of the 44 violent cases in countries with fewer than 25
  deaths in the last 3 published months, it marked 1.
- Baseline risk does almost as well (84% and 83%), a difference that could be chance. What the
  new score adds is a probability that can be read and checked.

**Escalation does not track violence**, its backtest of February to October 2026 showed
(`make validate`, [methodology and full results](docs/index-methodology.md)):

| Question | Result |
|---|---|
| Does escalation move with UCDP deaths? | **No** (Spearman 0.08) |
| Are flare-ups of violence detected? | Partly: 46% of 35, against 19% by chance |
| Does its weekly top 10 anticipate them? | **No**: 6%, against 5% by chance |
| Is the coverage bias removed? | Yes: the United States goes from 1st by volume to 82nd |
| Is it stable to its weights? | Yes (Kendall's tau ≥ 0.92) |

The definitions were fixed before running it and no parameter was changed afterwards.

**It has not been shown to find unusual weeks either**, which is why it stays experimental. In
a blind reading of 110 country-weeks of November and December 2026, done by an AI model,
something out of the ordinary had happened in 51% of the countries it ranked first and in 36%
of those with a normal score. The test asked for 80% and a clear difference, and this one could
be chance
([rules](validation/escalation/PROTOCOL.md) and [results](validation/escalation/RESULTS.md)).

A second formula, with deaths, news and political stability, tried to predict flare-ups. It
missed in development, where the news added nothing that could be told from chance, and was
dropped; the violence risk score came out of that attempt.

## Getting started

Requirements: Python ≥ 3.12, Node 26 (web app), Docker (Airflow only), `make`.

```bash
cp .env.example .env
make setup                 # venv + dependencies + dbt deps
make backfill DAYS=90      # 90 days of GDELT events (≈ 800 MB, a few minutes)
make sources               # World Bank, UCDP (required by dbt-build) and GeoNames cities
make backfill-gkg          # 7 days of GKG: headlines and images (≈ 4.7 GB download → 300 MB)
make dbt-build             # seeds + models + tests in DuckDB + export to data/serving
make web-setup             # web app dependencies (npm ci)
make web-dev               # map, index and dashboard at http://localhost:5173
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

**Without an AWS account** the map, the index and the dashboard work, with less: the stories
have no news type, keep the word list's colours and GDELT's places, and are not grouped by
event; the chat does not answer. With access to Bedrock, two commands and another
`make dbt-build` add the types, the places and the groups:

```bash
export AWS_PROFILE=<your profile>
.venv/bin/worldvision headlines classify   # about $0.02 per 1,000 headlines
.venv/bin/worldvision stories group
```

Orchestration with Airflow (optional: the commands above do the same by hand):

```bash
make up        # Postgres (Airflow's metadata) and Airflow 3 at http://localhost:8080
make down
```

## Layout

```
ingestion/          Python connectors (GDELT, World Bank, UCDP, GeoNames, reference) + `worldvision` CLI
enrichment/         LLM labels and story groups on Bedrock, between the two dbt passes
ask/                the news chat: router, search, answer and its HTTP API (Lambda)
serving/            exports the serving tables as runs behind a manifest (serving/contract.py)
web/                React + TypeScript app: the globe and the index map (MapLibre GL), charts (Observable Plot)
validation/         index backtest and violence risk test against UCDP, engine parity, map colours against labels, the chat's model test and router check
transform/          dbt project (staging → intermediate → marts, tests, seeds)
orchestration/      Airflow DAGs + Dockerfile (local); Lambda handlers + image (AWS)
infra/              Postgres init; Terraform for AWS (lake, Athena, Lambda pipeline, CloudFront)
docs/adr/           architecture decision records
docs/diagrams/      the architecture and chat diagrams (make diagrams redraws them)
docs/index-methodology.md  the index's formulas, backtest and limits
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
- [ADR-0015](docs/adr/0015-violence-risk.md) · A tested violence risk score, from recorded deaths and not from the news

## Roadmap

- [x] **Phase 0** · Repo, environment, Docker Compose, CI, ADRs
- [x] **Phase 1** · Local batch MVP: GDELT (Events + GKG) → Parquet → DuckDB → dbt → Airflow → serving layer → Streamlit (map + dashboard)
- [x] **Phase 2** · Instability index v1 on GDELT + UCDP + World Bank, backtested; its escalation score stays experimental ([ADR-0005](docs/adr/0005-instability-index.md))
  - v2 (December 2026): a violence risk score that passed its test, and a page that opens with it, renamed from "Instability index" to "Violence risk" ([ADR-0015](docs/adr/0015-violence-risk.md)); a formula to predict flare-ups from deaths and news missed and was dropped
  - not started: ACLED and ReliefWeb; news in other languages (GDELT translation feed), on the map first, starting with Spanish
- [x] **Phase 3** · Migration to AWS within the free plan: S3, Athena, Lambda, Terraform ([ADR-0006](docs/adr/0006-aws-serverless-lakehouse.md)); public demo as a static web app on CloudFront ([ADR-0007](docs/adr/0007-static-web-front-end.md))
- ~~**Phase 4** · Streaming (Redpanda, Spark Structured Streaming, ClickHouse) + updates pushed to the web map~~ · dropped: about $68 a month, more than ten times what the pipeline cost then, for a map at most an hour fresher ([ADR-0010](docs/adr/0010-no-streaming-phase.md))
- [x] **Phase 5** · NLP/AI on Bedrock, in batch inside the hourly pipeline: an LLM reads the map's headlines, embeddings group them, and a chat answers from them, each step measured on blind-labelled data before it shipped ([ADR-0009](docs/adr/0009-map-story-classifier-comparison.md))
  - each headline's news type and place, read by an LLM, down to the city it names, looked up in GeoNames and Natural Earth ([ADR-0011](docs/adr/0011-news-types-and-places-from-headlines.md)); stories about the same event grouped by headline embeddings ([ADR-0012](docs/adr/0012-group-same-event-stories.md))
  - ~~LLM summaries of each top country's week~~ · rejected: 81% of their sentences were fully supported by the headlines they cite, against the 95% set before measuring ([ADR-0013](docs/adr/0013-no-llm-country-summaries.md))
  - a public chat over the week's news: of 5 models, only Kimi K3.1 passed the test set before measuring (100% of 258 sentences supported by the headlines they cite), at $0.066 an answer, so it is bounded to 3 questions per visitor, $1 a day and $5 a month ([ADR-0014](docs/adr/0014-news-chat.md))
  - ~~own NER, pgvector~~ · dropped: GDELT's GKG already names each article's people and organizations, and the vectors stay in the lake instead of a database (at least $13 a month in AWS)
  - measured cost: [in the table above](#in-aws-live), all within the free plan's credits
- [x] **Phase 6** · Polish and publication: this README with fresh screenshots, an [MIT licence](LICENSE), and the running cost held within the free plan's credits until the plan ends in April 2027 ([ADR-0014](docs/adr/0014-news-chat.md), amendment)
  - ~~a custom domain~~ · dropped: the demo stays on its CloudFront address
  - since then (December 2026): a redesign that is easier to read and to use, the map on a phone, clock times in the reader's time zone, and pages and answers that show their shape while they load

## Sources and licences

- The code is under the [MIT licence](LICENSE); the data keeps its sources' licences, below.
- [GDELT Project](https://www.gdeltproject.org/): open data, free to use with attribution.
- Map images are **not stored**: they load from the original outlet publishing the story.
- Basemap: [CARTO](https://carto.com/attributions) styles with [OpenStreetMap](https://www.openstreetmap.org/copyright) data.
- Country shapes: [Natural Earth](https://www.naturalearthdata.com/) (public domain), via
  `world-atlas`: 1:50m on the index's map, 1:110m on the dashboard's. The news map's point
  for each country, and for each state or province a headline names, is Natural Earth's 1:10m
  label point.
- [GeoNames](https://www.geonames.org/) (CC BY 4.0): ISO / FIPS country codes, and the
  cities of 1,000 people or more where the map places a story whose headline names one.
- CAMEO codes published by GDELT.
- [UCDP](https://ucdp.uu.se/) Georeferenced Event Dataset, final and candidate (CC BY 4.0).
- [World Bank](https://data.worldbank.org/) indicators (CC BY 4.0).
