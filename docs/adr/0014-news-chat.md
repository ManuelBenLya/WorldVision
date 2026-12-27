# ADR-0014 · A public news chat: Kimi K3.1 answers from the week's headlines, within fixed limits

- **Status:** accepted
- **Date:** 2026-12-17
- **Builds on:** ADR-0007 (the static web app), ADR-0011 (each headline's type and place),
  ADR-0012 (stories grouped by event, and their vectors), ADR-0013 (no country summaries)
- **Amends:** ADR-0007 and ADR-0010: the app gets one API, the chat's. The map's data stays
  static files.

## Context

ADR-0013 rejected LLM summaries of a country's week: they added what the headlines did not
say. A chat over the news writes from the same headlines and risks the same faults, with
no fixed answers to check in advance. It is also what a visitor of a news map wants to do:
ask "what happened in Spain this week?" and get an answer that points at the stories.

**What the chat is:**
- A question in any language gets an answer in that language, from the map's last 7 days
  and nothing else.
- The answer is a short intro, up to 6 points and a note. Each point rests on one story,
  and the reader can open that story on the map.
- A follow-up continues the conversation.
- It declines what the stories cannot answer: a poem, a forecast, an opinion.

**How it answers** (`ask/`):
1. **Routing.** gpt-oss-120b (medium reasoning) turns the question and the conversation
   into a search: countries, continents, news types, days and search words.
2. **Search.** The search words are embedded with Titan Text Embeddings v2, as the
   stories' headlines were (ADR-0012). The stories are ranked by importance, or by
   closeness to the words. Stories of the same event are merged.
3. **Answer.** The answering model writes the answer as JSON.
   - A check refuses a wrong format, a citation of a story that was not given, or a point
     that is too long.
   - The model gets one retry with the fault.

**The test was set before any model ran.** It is in `validation/ask/PROTOCOL.md`, with the
questions in `questions.csv` (commit 5ebb075), amended once before the test run.
- **Questions:** 40, in 15 languages. 5 of them must be declined and 3 have a follow-up.
- **Inputs:** every candidate answers from the same retrieved stories.
- **Labels:** every sentence is labelled blind, with the headlines it cites:
  - `supported`: every fact is in the cited headlines;
  - `partial`: one detail is not;
  - `unsupported`: the sentence says something no cited headline says.
- **Criterion**, all of:
  - at least 95% of the sentences `supported`, and none `unsupported`;
  - at least 4 of the 5 declines;
  - at least 38 of the 40 answers in the question's language.
- **Choice:** the cheapest model that passes.

## Measurements

One snapshot of the map window (2026-12-17 17:21 UTC), 40 questions, 5 candidates on
Bedrock in eu-west-1. The run cost $3.11.

| Model | Sentences | Supported | Partial | Unsupported | Declined | Language | $ per answer | Result |
|---|---|---|---|---|---|---|---|---|
| gpt-oss-120b | 261 | 90.8% | 24 | 0 | 5/5 | 34/40 | 0.0012 | fail |
| Qwen3-VL 235B | 256 | 80.1% | 50 | 1 | 5/5 | 40/40 | 0.0025 | fail |
| MiniMax M2.5 | 293 | 78.8% | 60 | 2 | 5/5 | 39/40 | 0.0034 | fail |
| Amazon Nova Pro | 306 | 92.8% | 18 | 4 | 4/5 | 36/40 | 0.0037 | fail |
| **Kimi K3.1** | 258 | **100%** | 0 | 0 | 5/5 | 40/40 | 0.0664 | **pass** |

- **Sentences** are the points plus the intros and notes that state facts. Over all
  models: points 940 supported, 133 partial and 4 unsupported of 1,077; intros and notes
  275, 19 and 3 of 297.
- **Kimi K3.1 per answer:**
  - cost at most $0.10;
  - 15 seconds at the median, 24 at the 90th percentile;
  - notes of at most 44 words and intros of at most 15.
- **The others are faster:** a median of 3.5 seconds (Nova Pro) to 7.8 (MiniMax, whose
  90th percentile is 42 seconds).
- **Their faults** were the ones of ADR-0013:
  - details added from the model's own knowledge ("former president", "journalist");
  - plans told as done, and actors that swap;
  - translations that change the meaning: an air strike became a labour strike
    ("huelga"), pardons became an amnesty, a birth became a delivery.
  - Nova Pro declined one question it should have answered.
  - gpt-oss-120b answered six questions in English instead of the question's language.
- The router's cost is the same for every model and is not in the table.

**How the labels were made:**
- Claude labelled every sentence, blind; Claude was not a candidate.
- Conventions written down while labelling:
  - impeachment told as removal, or "protested" where the headline says "warned", is
    `partial`;
  - background the headline does not give is `partial`;
  - a buyer that no headline names is `unsupported`.
- **The language check deviates from the protocol.** A script flagged the answers whose
  language differed from the question's, and Claude reviewed the flagged ones, knowing the
  model. The language of an answer is hard to mislabel, but it was not blind.
- **The user's blind sample** of 50 sentences (`points_user.csv`) was not labelled: on
  2026-12-18 the user chose not to. The protocol's second look is missing, and the result
  rests on Claude's blind labels alone. The sample stays in the repository for anyone to
  label; it would overturn the result only with partial or unsupported sentences of Kimi
  K3.1 that Claude labelled `supported`.
- All labels are in `validation/ask/labels/`. `key.csv` names the model of each row.

**Changes after the run**, none of which changes its results:
- The search no longer gives the model one story twice when two searches return it with
  different headlines merged into it (they are compared by id).
- The router no longer reads `true` as story number 1.
- The check refuses a note longer than 60 words. No note of Kimi K3.1 passed 44.

## Decision

**Kimi K3.1 writes the answers**, through its global inference profile. gpt-oss-120b
routes and Titan embeds the search words.

It costs about 20 times the other candidates per answer, so the chat is bounded:

| Limit | Value | Where |
|---|---|---|
| Questions per visitor (browser) | 3 a day (UTC) | DynamoDB |
| Visitors' questions, all together | $1 a day | DynamoDB |
| Answers at a time | 2 | DynamoDB |
| Questions per conversation | 3, an example's answer included | DynamoDB |
| Question length | 300 characters | the function |
| Bedrock per question | $0.35, then it stops | the function |

- **Visitors.** A visitor is an anonymous random id their browser draws once and keeps
  (`localStorage`), sent with every request. The function counts the hash of that id,
  keyed with a random salt that changes every day.
  - No IP address is used, and the id itself is never stored.
  - One visitor's days cannot be linked.
  - The function's logs keep each question, without the id, for 14 days: they show what
    the chat is asked and how it fails.
  - **Why not the IP address**, as first deployed: the first tests in production came from
    a connection behind carrier-grade NAT. One machine reached CloudFront from at least two
    public addresses, in different networks, changing from one connection to the next. Its
    questions were counted against two visitors, and strangers behind the same addresses
    would have shared one count.
- **Money.** Each question reserves $0.15 of the day's dollar before it is answered.
  - The test's dearest answer cost $0.10, so the reservation covers it.
  - The actual cost replaces the reservation after, so a day can end a few cents over the
    dollar, never more than the 2 answers in progress could add.
  - $1 a day is about 15 answers.
- **Refunds.** A question that is not answered (a limit, a failure) does not count. What
  Bedrock was paid for it stays spent.
- **Examples.** Five example questions are answered every day at 04:10 UTC, after the daily
  build:
  - in English, Spanish and French;
  - free to open, outside the visitor's 3 questions and the $1;
  - about $0.33 a day;
  - a visitor can ask a follow-up to one.

**How it runs:**
- **Stories.** `srv_ask_stories` gives every titled story of the window, with up to three
  of its other headlines and its vector (`stg_enrichment__story_vectors`).
  - Both exports write it to the lake's `ask/` prefix, under the serving contract and with
    the same run id as `serving/`.
  - `ask/` is private: CloudFront serves only `serving/*`.
- **The function.** `ask` runs the pipeline's image (`handlers.ask`).
  - It keeps the stories in memory and reloads them when the manifest names a new run.
  - Its function URL accepts only requests signed by CloudFront (origin access control
    for Lambda).
  - CloudFront serves it at `/api/*`, uncached, with a 60-second read timeout.
  - The browser sends the SHA-256 of the body, which a signed POST needs, and its visitor
    id (`x-visitor-id`), the only header CloudFront forwards besides the body's type.
- **State.** The limits, the day's salts and the conversations are in the DynamoDB table
  `worldvision-ask`. Every item expires.
  - A follow-up is answered from the stored conversation, not from what a browser sends.
- **Examples.** The answers are written to `serving/ask/examples.json`, which CloudFront
  keeps for a minute.
- **The web.** "Ask the news" opens the chat in the map page's side panel.
  - Each point has a numbered citation, and the answer's stories are numbered on the
    globe, whatever the filters.
  - A citation opens the story, flies the globe to it and marks it with a wider pulse.
  - "Back to the answer" returns to the conversation.
  - The panel says that an AI wrote the answer and names the model.

## Consequences

- ✅ Answers cite what they say. In the test, every sentence of the chosen model was
  supported by the headlines it cited.
- ✅ The cost has a ceiling: at most $1.33 a day, whatever the traffic (since 2026-12-18,
  $5 a month of questions and about $1.40 of examples: amendment below).
  - The Bedrock budget alerts at $50 a month and the account's budget at $65 (since
    2026-12-18, $20 and $35: amendment below).
- ✅ No IP address is used or stored, and the app reads the map's data as before: static
  files, no database behind the map.
- ⚠️ **The 3 questions bind an honest visitor, not an abuser.** Clearing the browser's
  storage, or a script that draws a new id for every request, gets 3 more. The day's
  dollar still caps what that costs; it does not keep the day's answers for others.
- ⚠️ **The ceiling is more than the credits cover.** If every day reaches it, the chat
  costs about $40 a month, on top of about $20 for the rest. The free plan's credits do not
  cover that until the plan ends in April 2027. The examples alone cost about $10 a month.
  **Resolved on 2026-12-18** by the amendment below.
- ⚠️ **The function shared the account's Lambda concurrency (10) with the pipeline.**
  - The 2 answer slots bound Bedrock, not Lambda: a refused request still runs the
    function for a moment.
  - A burst of requests could throttle a pipeline run.
  - **Resolved on 2026-12-18:** the quota is now 1,000, and `ask` reserves 4 (the 2
    answer slots, the examples, and one for the quota and refusals); beyond them
    Lambda answers 429, which the panel shows as the chat being unavailable.
- ⚠️ **15 seconds is a long wait for a chat.** The panel says so while it waits.
  - Since 2026-12-27 it shows the step the answer is probably at, a bar, the shape of an
    answer and headlines of the map to read (`web/src/ask/AskWait.tsx`). The API answers
    once, so the steps follow the usual times, not signals from the function: the bar never
    fills before the answer is there.
  - CloudFront gives up after 60 seconds. An answer that comes later is lost to the
    visitor but still counted.
- ⚠️ **One test.** 40 questions on one snapshot, with one labeller: the user's sample was
  not labelled. The answers of a public chat will be more varied than these.
- ⚠️ The chat inherits the map's places: a story whose headline names no country keeps
  GDELT's place (ADR-0013), so "news from Nepal" may include one that is not.
- **Revisit when:**
  - someone labels the user's sample and disagrees with Claude's labels;
  - a cheaper model passes the same test: run `python -m validation.ask` with
    `run --set test --models …`, then `label` and `score`. The prompts are pinned by a
    fingerprint test;
  - the cost or the abuse passes what the limits allow for.

## Amendment (2026-12-18): a monthly cap and weekly examples, so the credits reach April

The free plan closes the account when its credits run out, and the demo with it. On
2026-12-18 about $120 of credits were left for the 110 days to 2027-04-07 (an estimate:
the balance is shown only in the billing console). At the measured rates, the rest of the
system costs about $0.80 a day (about $88) and the daily examples $0.33 a day (about $36):
about $124 before any visitor asks anything.

- **The examples are answered once a week,** on Mondays at 04:10 UTC: about $5 until
  April. The panel says the day they were answered. Late in the week a cited story may
  have left the 7-day map; its panel then says it is no longer on the map.
- **Visitors' questions get a monthly cap of $5,** about 75 answers, besides $1 a day. A
  question reserves its $0.15 on both budgets in one DynamoDB transaction, so neither cap
  is passed and a refused question touches neither. `/api/quota` says which budget is
  spent (`budget_spent`), and the panel says when questions open again.
- **Worst case until April:** about $88 of the rest, $5 of examples and $25 of questions
  (five calendar months, December's last two weeks to April's first): about $118, at the
  edge of the estimated credits. It needs visitors to spend every month's cap.
- **The budget alerts follow the new ceiling:** a month now costs about $31 at most, so
  the account's budget alerts at $35 (was $65) and Bedrock's at $20 (was $50). Alerts at
  $65 would never fire.

## Amendment (2026-12-27): asking for an opinion about the world is a question about the news

A visitor asked the chat how it saw the world and whether this was a difficult stage. It
answered only that it takes questions about the news. The router had called the question
`off_topic` because it asks for an opinion, so Kimi K3.1 got no stories.

- **`ask/ROUTER.md` now says that a request for an opinion about the world or the news is
  `news`.** The answer gives what the headlines report and says in its note that they
  cannot give the judgement (rule 8 of `ask/ANSWER.md`, which has not changed).
- **Measured before publishing** with rules set first (`validation/ask/PROTOCOL.md`,
  "Router check"): broad questions read as news went from 10 of 13 to 13 of 13, and all 11
  that must be refused still are.
- **The model test stands.** Its 50 questions are answered or refused as before, from
  stories as alike as between two runs of the old prompt.
- A change to `ROUTER.md` alone can be checked this way, with
  `python -m validation.ask.routes`. A change to `ANSWER.md` or to the model still needs
  the whole test.
