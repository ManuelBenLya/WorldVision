# ADR-0010 · No streaming phase: its cost buys nothing the map needs

- **Status:** accepted
- **Date:** 2026-12-12
- **Amends:** the roadmap (Phase 4 is dropped), ADR-0004 and ADR-0007 (no push backend)

## Context

The roadmap planned Phase 4 as streaming:
- Redpanda as the broker, Spark Structured Streaming to process, ClickHouse to query;
- a backend pushing updates to the web map.

It was written before Phase 3 measured what the cloud costs, and before the map became a
static site that refreshes itself. With both known, the question is whether streaming
buys anything worth its cost.

**What streaming would buy.**
- GDELT publishes one file every 15 minutes, so no pipeline can show an event sooner than
  that.
- The public map is rebuilt every hour from data ingested every 15 minutes, so its data
  are 15 to 75 minutes old. Streaming would cut at most about an hour of delay.
- The default window is 24 hours (and up to 7 days), so that hour changes little of what a
  visitor sees.
- The web app already updates without a reload. It reads the manifest every 60 seconds
  and swaps in a new run without moving the camera (ADR-0007).

**What it would cost.** Prices are on demand in eu-west-1 for a month of 730 hours. Data
and request charges come on top.

| Option | Per month |
|---|---|
| **The whole Phase 3 pipeline today** (measured, ADR-0006) | **about $6** |
| Redpanda, Spark and ClickHouse on one EC2 `c7i-flex.large` (2 vCPU, 4 GB) with 20 GB of gp3 | about $68 |
| The same on `m7i-flex.large` (8 GB, room for all three) | about $80 |
| `t4g.small` (2 GB) | about $15, too small for Spark next to a broker and a database |
| Amazon MSK Serverless | $630 in cluster-hours alone |
| Kinesis Data Streams on demand with Managed Service for Apache Flink (two KPUs at least) | about $33 + $175 |

The account has no free EC2 hours: the free plan replaced them with credits.

**Constraints:**
- No out-of-pocket cost (ADR-0006).
- $138 of credits left, and a plan that ends on 2027-04-07 or when the credits run out,
  whichever comes first. The account then closes.

The cheapest workable server (about $68 a month), on top of the pipeline's $6, would
spend the credits by about February 2027. That would close the account, and the public
demo with it, two months early.

**Running it on the laptop only** costs no money, but not nothing:
- three more systems to run and keep current;
- a live map that only exists while the laptop is on, which is the constraint Phase 3
  removed;
- a public demo that could not show it.

## Decision

- **Phase 4 is dropped.** Streaming would multiply the running cost by more than ten for
  a fresher map that no use of it needs.
- **The batch pipeline stays** as it is: ingestion every 15 minutes, the map hourly and a
  full build daily (ADR-0006).
- **The web app keeps polling** its manifest. No push backend is built.
- **Fresher data, if ever needed, comes from the same code run more often.** Running the
  map path after every ingestion instead of hourly would cost an estimated $15 more a
  month: the reads of Athena and S3 times four. It adds no new system. It is not done
  now either: nothing needs it.
- **Phase 5 (NLP/AI) comes next.** It starts with the headline classifier that ADR-0009
  measured: about $2 a month for a visible gain in the map's colours.

## Consequences

- ✅ The running cost stays at about $6 a month, and the credits outlast the free plan.
- ✅ One pipeline and one set of tools to maintain: no second path to keep consistent with
  the batch one.
- ⚠️ The project does not show a message broker or stream processing. It shows a measured
  decision not to use them.
- ⚠️ The public map stays up to 75 minutes behind the news.
- **Revisit when:**
  - the product needs a source that is real time at its origin, such as social media
    reactions to each story, rather than files every 15 minutes;
  - someone needs the map fresher than 15 minutes;
  - the project moves to a paid account with a budget for it.

  Measure again before choosing the tools.
