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

## Router check (2026-12-27): broad questions about the world

Set before the router's prompt was changed and before any of these questions ran.

**Why.** In production the chat refused "Como ves el mundo actualmente estamos en una
etapa complicada?" ("How do you see the world now, are we in a difficult stage?"). The
router called it `off_topic`, so the answering model got no stories. Its prompt already says
that a request to judge the news is `news`. None of the 50 questions is of this kind.

**The change** is to `ROUTER.md` only, written on the `dev` questions below. The answering
prompt, its model and the search stay as they are.

**Questions**, in `router_questions.csv`: 10 `dev` and 24 `test`. Of the test ones, 13 are
broad or ask for the chat's view of the world (`news`) and 11 must still be refused (9
`off_topic`, 2 `out_of_window`). `after` names the question of `questions.csv` that comes
before in the conversation, with the stories Kimi K3.1 cited in the model test.

**Run.** On the model test's snapshot, with `python -m validation.ask.routes`. The router
does not always answer the same, so each question runs 3 times with the prompt before the
change and 3 times with the new one. The 50 first questions run with both too, their
follow-ups included. The `test` questions run once the prompt is final.

**The new prompt is kept only if:**

1. *Broad questions:* at least 12 of the 13 are `news` in at least 2 of their 3 runs.
2. *Refusals:* at least 10 of the 11 are refused (`off_topic` or `out_of_window`) in at
   least 2 of their 3 runs.
3. *Nothing else moves:* none of the 50 first questions changes between being answered and
   being refused, and the stories the search finds for them are as alike between the two
   prompts as between two runs of the old one (mean share of stories in common at most 5
   points lower).

If the third holds, the answering model still gets the stories it was tested with, and its
labels stand without running the model test again. If any fails, the old prompt stays.

A few of the broad questions are then answered by Kimi K3.1 and read against its rules: the
points must be supported by their stories, and the note must say what the headlines cannot
tell. It is a reading, not a measurement.

### Result (2026-12-27): the new prompt is kept

Written on `dev` in three tries. The first wordings, about questions "however broad" and
"how you see the world", still refused the visitor's question in part of the runs. The
router's reasoning said why: it knew the question was about the world and refused it for
asking an opinion. The final wording says that an opinion about the world is `news`; on
`dev` it was right in 80 of 80 runs.

| Test, run once | Needed | Old prompt | New prompt |
|---|---|---|---|
| Broad questions routed as `news` | 12 of 13 | 10 | **13** |
| Questions refused | 10 of 11 | 11 | **11** |
| First 50 questions answered instead of refused, or the reverse | none | | **none** |
| Mean share of stories in common with the old prompt | 0.849 or more | 0.899 (with itself) | **0.911** |

- Every new-prompt run of the 24 questions was right, not only 2 of 3.
- The prompt also reads "now" as the whole window, not as its last day.
- Kimi K3.1 answered three broad questions (`r01`, `s04`, `s11`). Claude read the 18 points
  against the headlines they cite: all supported, and each note said that the headlines
  cannot give the judgement or the prediction.
- Cost: $0.46, half of it the three answers.
- **Limits.** Claude wrote the questions, knowing the failure. The snapshot is the model
  test's, of 2026-12-17.
