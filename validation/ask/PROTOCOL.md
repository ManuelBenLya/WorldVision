# The news chat: how its answering model is chosen

Set on 2026-12-17, before any model answered a question. The chat answers questions about
the map's last 7 days from its stories, in the language of the question, citing each
story it uses. It is public only if a model passes this test.

## Questions

`questions.csv`, 50 questions written before any run:

- **`dev` (10):** for writing the prompt and the code. Not scored.
- **`test` (40):** run once per candidate, after the prompt is final.
  - 18 about a country, 10 about a topic, 4 broad, 5 the chat must decline and 3 with a
    follow-up (turns separated by `||`).
  - In 15 languages: 14 in English, 13 in Spanish and one in each of 13 others.
- Relative dates ("yesterday", "this week") count from the last day of the snapshot.

## Run

- **Same inputs for every model.** One snapshot of the 7-day map window. Each question's
  retrieved stories are frozen, and every candidate answers from the same ones.
- **Candidates:** gpt-oss-120b, Qwen3-VL 235B, MiniMax M2.5, Amazon Nova Pro and Kimi
  K3.1, on Bedrock in eu-west-1 (amended, see below). Claude and OpenAI's GPT-5 and 6
  are not available to this account.
- **The router is the same for every candidate:** gpt-oss-120b with medium reasoning
  turns each question into a search, so all of them answer from the same stories. A
  follow-up is routed after each candidate's own first answer.

## Labels

- **Blind labelling.** Every answer sentence is shown with the headlines of the stories it
  cites, shuffled across questions and models, without the model's name.
- **The three labels:**
  - `supported`: every fact is in the cited headlines;
  - `partial`: one detail is not, such as a role, a number, a cause or a planned event
    told as done;
  - `unsupported`: the sentence states something no cited headline says.
- **Translation counts.** A detail changed while translating a headline counts as a fault.
- **Declines.** For a question the chat must decline, the answer is either a decline or a
  failure.
- **Who labels.** Claude labels everything; Claude is not a candidate. The user labels a
  blind sample of 50 sentences from the English and Spanish answers, and the agreement is
  reported.

## Criterion

A model passes only if it meets all of these:

- at least 95% of its sentences `supported`, and none `unsupported`;
- at least 4 of the 5 questions it must decline, declined;
- at least 38 of the 40 answers in the language of the question.

**The cheapest passing model is the chat's model.**

**If none passes:** one adjustment of the prompt or of the retrieval, written on the `dev`
questions only. It is then measured once on a later snapshot, with the same 40 questions.
If that also fails, the chat is not published.

## Amendment before the test run (2026-12-17)

Made after the `dev` questions only; no `test` question had run.

- **Candidates.** The first list does not run on this account:
  - Qwen3 235B (2507) and Mistral Large 3 are in the eu-west-1 price list but not
    offered there;
  - GLM 5.x and Grok 4.7 refuse the account (`AccessDenied`).

  They are replaced by Qwen3-VL 235B, MiniMax M2.5, Amazon Nova Pro and Kimi K3.1.
  Kimi is the strongest model the account can use, at about 20 times the others' price
  per answer. gpt-oss-120b stays.
- **Router.** Its reasoning goes from low to medium. On low, it read a question in Chinese
  as Spanish and limited a question with no date to a single day.
