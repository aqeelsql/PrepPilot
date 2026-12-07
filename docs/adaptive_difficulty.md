# Adaptive difficulty

Picks the difficulty of the **next** interview question from how well the candidate
has been answering, by adding one short instruction to the question-generation
prompt, then has the existing question judge verify the generated question
actually matches that difficulty before it's shown. No new model, no difficulty
levels beyond the three bands below, no state machine.

**Always on.** There is no setting that turns this off — fail-open (an
exception, or an evaluation that's still pending) is a safety fallback, not a
switch: it leaves the prompt unmodified for that one question and records why
in the stored trace (see below), never silently or permanently.

## Purpose

A fixed interview asks the same difficulty of question whether the candidate
is sailing through or clearly struggling. Adaptive difficulty nudges the next
question toward what the candidate is actually ready for — easier and more
guided when they're struggling, harder and more probing when they're doing
well — using only information the interview already collects (the per-answer
Content score from `question_gen/evaluator.py`).

## Bands

| Band | Average Content (last `ADAPTIVE_WINDOW` answers) | Instruction added to the prompt |
|---|---|---|
| **Low** | below `ADAPTIVE_LOW` (default 50) | "The candidate is struggling. Ask a simpler, more guided question on the same topic, or a clarifying one." |
| **Mid** | between `ADAPTIVE_LOW` and `ADAPTIVE_HIGH` | "The candidate is doing fine. Ask a question of similar difficulty on a new topic." |
| **High** | at/above `ADAPTIVE_HIGH` (default 75) | "The candidate is strong. Ask a harder question with a trade-off, or probe deeper into their last answer." |

Exactly `ADAPTIVE_LOW` is **Mid**; exactly `ADAPTIVE_HIGH` is **High**. Only the
**Content** score is used — never Communication, Confidence or Overall, since
those measure delivery, not whether the answer was substantively right.

The **first** question has no score yet, so its band comes from the session's
**starting difficulty** instead: Easy → Low, Medium → Mid, Hard → High.
Default is Medium.

## The difficulty check (question judge)

The question judge (`question_gen/judge.py`) already checks every generated
question against the role/JD/resume before it's shown. For a question
generated for a **Low** or **High** band, the same judge call also checks:

- **LOW** means: a single concept, definition, guided or clarifying question.
  No multi-step scenario, no trade-off.
- **HIGH** means: a scenario, trade-off or deeper probe that needs reasoning
  and justification across more than one consideration.
- **MID is never checked** — reported as "same level, not checked".

This adds no extra LLM call for a question that passes relevance and
difficulty on the first try — it's one more field (`difficulty_match`, plus a
one-sentence `difficulty_reason`) in the judge's existing JSON response.

**Relevance always wins over difficulty.** A relevance failure behaves exactly
as before (regenerate, up to the judge's existing `MAX_ATTEMPTS`/
`QUESTION_LOOP_BUDGET_S`, falling back to the fixed question if that loop is
ever exhausted). A question that passes relevance but fails the difficulty
check is regenerated too — with the same instruction plus a short note of
what was wrong — but only up to `ADAPTIVE_MAX_DIFFICULTY_RETRIES` times
(default 2), and those retries spend the *same* attempt/time budget, never an
extra one. If the retries (or the budget) run out, the last relevant question
is shown anyway, marked `mismatch_accepted` — **a difficulty mismatch never
falls back to the fixed question**; only an exhausted relevance check does.

If the judge's response has no usable `difficulty_match` (missing or not a
boolean — a parsing edge case, not a verdict), the check fails open: the
question is accepted and marked `unavailable`. This is a language-model
judgement, a strong signal, not a guarantee — a mis-scored answer or a
borderline question can still slip through either way.

## Worked example (six questions)

With the default window of 2, the band for each question is the average of
the two most recent **evaluated** (status `ok`) Content scores so far —
`skipped`, `failed` and still-`pending` answers are excluded from the
average entirely.

| Q | Content scores so far | Band used for the **next** question | Why |
|---|---|---|---|
| 1 | (none) | Mid | Start difficulty = Medium (default), no score yet |
| 2 | [82] | High | 82 ≥ 75 |
| 3 | [82, 90] | High | avg(82, 90) = 86 ≥ 75 |
| 4 | [82, 90, 35] | Mid | avg(90, 35) = 62.5 (last two answers) |
| 5 | [82, 90, 35, 20] | Low | avg(35, 20) = 27.5 < 50 |
| 6 | [82, 90, 35, 20, 70] | Low | avg(20, 70) = 45 < 50 |

## Configuration

| Setting | Default | Purpose |
|---|---|---|
| `ADAPTIVE_LOW` | `50` | Below this average Content is Low |
| `ADAPTIVE_HIGH` | `75` | At or above this average Content is High |
| `ADAPTIVE_WINDOW` | `2` | Number of recent evaluated answers averaged |
| `ADAPTIVE_WAIT_SECONDS` | `2.0` | Max wait for the latest answer's evaluation if it's still pending |
| `ADAPTIVE_MAX_DIFFICULTY_RETRIES` | `2` | Regenerations allowed for a difficulty mismatch (inside the existing attempt/time budget) |

Invalid values (not a number, a non-positive window) silently fall back to
the default — this never raises or blocks an interview.

## Data fields

- `interviewsessions.startDifficulty` — `"easy" | "medium" | "hard"`, default `"medium"`. Set once at session creation from the start screen's "Starting difficulty" control; old sessions without it are treated as `"medium"`.
- `questions.adaptiveBand` — `"low" | "mid" | "high" | null`. The band that actually shaped this question's prompt. Null only on a fail-open (an exception planning this question) or on a question that predates this feature.
- `questions.adaptiveTrace` — the full decision trace for this question: `scores_considered` (the valid Content scores averaged), `skipped_unevaluated` (how many answers were excluded as unevaluated), `average`, `band`, `instruction` (the sentence added, or null), `wait_timed_out`, `applied` (true only when the instruction really went into the prompt), `reason` (why not, when `applied` is false), `is_first_question`, `start_difficulty`.
- `questions.difficultyCheck` — `{"status", "retries", "attempts"}`. `status` is one of `passed`, `passed_after_retry`, `mismatch_accepted`, `not_checked`, `unavailable`. `attempts` lists every judged attempt for this question: `attempt`, `question` (the text), `passed_relevance`, `difficulty_match`, `reason` — so a rejected first attempt is visible, not just the one that was finally shown.

Both `adaptiveTrace` and `difficultyCheck` are null on a question stored
before this feature existed; the interview screen, report and admin view all
treat that the same as "nothing to show", never an error.

## How a question is chosen (flow)

1. Collect the Content scores of this session's answers with evaluator status `ok`, in question order. `skipped`, `failed` and still-`pending` answers are excluded (they carry no information, but are counted in `skipped_unevaluated`).
2. If the **most recent** answer's evaluation is still `pending`, wait up to `ADAPTIVE_WAIT_SECONDS` (polling every 0.2s), then proceed without it if it still hasn't resolved (`wait_timed_out: true` in the trace). This is the only added latency, and it's hard-capped.
3. Average the last `ADAPTIVE_WINDOW` of those scores → a band (Low/Mid/High), or the start-difficulty band if there's no score yet.
4. Turn the band into one instruction line (plus, when available, the previous question and a short summary of the last answer) and append it to the existing question-generation prompt.
5. The question judge checks the resulting question against role/JD/resume (unchanged) and, for Low/High, against the band's definition above — regenerating on a difficulty mismatch per the retry rules above.
6. Store the band, the full trace and the difficulty-check result on the new question document.

No step here makes an extra LLM call beyond a genuine difficulty-mismatch
regeneration, and any error anywhere in this path falls back silently to
today's unmodified prompt (fail-open, matching how the rest of `question_gen`
already treats judge/evaluator failures) — recorded in the trace, not hidden.

## What the screen shows

One short line is shown with each question, taken verbatim from the stored
trace (`question_gen/adaptive.py`'s `wording()` — never recomputed on the
frontend), on the interview screen, in the session report, and in the
exported PDF / shared report:

- First question: `Starting difficulty: Medium (your choice).`
- Low band, checked and passed: `Adaptive difficulty: simpler question, because your last answers averaged 38%. Difficulty check: passed.`
- High band, checked and passed: `Adaptive difficulty: harder question, because your last answers averaged 88%. Difficulty check: passed (scenario question).`
- Mid band (never checked): `Adaptive difficulty: same level, because your last answers averaged 62%.`
- After a retry: `... Difficulty check: passed after 1 retry.`
- Mismatch accepted: `... Difficulty check: not met, relevance was prioritised.`
- Adaptation not applied at all (fail-open): `Adaptive difficulty: same level (no score yet).`
- No valid score yet, but a band was still chosen from the session's start difficulty (e.g. Low because start difficulty was Easy): `Adaptive difficulty: simpler question (no score yet).` — names the real band, never flattened to "same level".

The admin question detail view additionally shows the full trace and the
table of every judged attempt (including a rejected first attempt), for
auditing/demonstration — nothing there is shown to the candidate.

## Known limitations

- Both the relevance and difficulty checks are a language-model judgement,
  not ground truth — a mis-scored answer or a borderline question can still
  push the band, or the difficulty verdict, the wrong way for one question.
- "Harder" and "simpler" are the question-generating LLM's own interpretation
  of the instruction and of the difficulty definitions, not a calibrated
  difficulty scale — there's no guarantee question N+1 is *exactly* one notch
  harder than question N, only that the model was asked (and then checked)
  to aim that way.
- The thresholds (`ADAPTIVE_LOW`/`ADAPTIVE_HIGH`/`ADAPTIVE_WINDOW`/
  `ADAPTIVE_MAX_DIFFICULTY_RETRIES`) are design parameters, not learned from
  data — they're a reasonable starting point to tune once real sessions are
  available (see the stored trace and the admin view for auditing).
