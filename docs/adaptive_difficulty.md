# Adaptive difficulty

Picks the difficulty of the **next** interview question from how well the candidate
has been answering, by adding one short instruction to the question-generation
prompt. No new model, no difficulty levels beyond the three bands below, no
state machine — just a pure function over recent scores plus one line of text.

Off by default. With `ADAPTIVE_MODE=off`, the generated prompt is byte-for-byte
identical to the prompt before this feature existed.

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
| `ADAPTIVE_MODE` | `off` | `off`, `shadow` (compute + log only) or `on` |
| `ADAPTIVE_LOW` | `50` | Below this average Content is Low |
| `ADAPTIVE_HIGH` | `75` | At or above this average Content is High |
| `ADAPTIVE_WINDOW` | `2` | Number of recent evaluated answers averaged |
| `ADAPTIVE_WAIT_SECONDS` | `2.0` | Max wait for the latest answer's evaluation if it's still pending |

Invalid values (not a number, a non-positive window, an unrecognised mode)
silently fall back to the default — this never raises or blocks an interview.

## Data fields

- `interviewsessions.startDifficulty` — `"easy" | "medium" | "hard"`, default `"medium"`. Set once at session creation from the start screen's "Starting difficulty" control; old sessions without it are treated as `"medium"`.
- `questions.adaptiveBand` — `"low" | "mid" | "high" | null`. The band that actually shaped this question's prompt. Null when the feature was off, or the question predates this feature.
- `questions.adaptiveBandShadow` — same values, **only** set in shadow mode: the band that *would have* been used, for comparison, without touching the prompt.

Both fields are optional and additive — nothing reads them unless adaptive
difficulty is in use, and their absence is treated as "off".

## Modes

- **off** (default): no computation happens at all; the prompt is unchanged.
- **shadow**: the band is computed and logged (and stored in `adaptiveBandShadow`), but the prompt is **not** changed — use this to sanity-check the bands against real sessions before turning generation on.
- **on**: the band's instruction is appended to the question-generation prompt, and `adaptiveBand` is stored on the new question.

## How a question is chosen (flow)

1. Collect the Content scores of this session's answers with evaluator status `ok`, in question order. `skipped`, `failed` and still-`pending` answers are excluded (they carry no information).
2. If the **most recent** answer's evaluation is still `pending`, wait up to `ADAPTIVE_WAIT_SECONDS` (polling every 0.2s), then proceed without it if it still hasn't resolved. This is the only added latency, and it's hard-capped.
3. Average the last `ADAPTIVE_WINDOW` of those scores → a band (Low/Mid/High), or the start-difficulty band if there's no score yet.
4. In `on` mode, turn the band into one instruction line (plus, when available, the previous question and a short summary of the last answer) and append it to the existing question-generation prompt. The question judge (`question_gen/judge.py`) checks the resulting question exactly as it always has — this feature never touches the judge's retry loop or time budget.
5. Store the band on the new question document.

No step here makes an extra LLM call, and any error anywhere in this path
falls back silently to today's unmodified behaviour (fail-open, matching how
the rest of `question_gen` already treats judge/evaluator failures).

## Rollout steps

1. **Off.** Confirm the generated prompt is unchanged (it is, by construction).
2. **Shadow.** Set `ADAPTIVE_MODE=shadow` and review the logged/stored bands against real sessions — do they look sensible given what you'd expect from the answers?
3. **On for test sessions.** Set `ADAPTIVE_MODE=on` for a handful of test interviews and read the actual generated questions — do they sound appropriately easier/harder, not just differently worded?
4. **Compare.** Run a small side-by-side (with and without adaptive mode) and ask users which interview felt better matched to their level.

## Known limitations

- It depends on evaluator accuracy: a mis-scored answer (the evaluator is an
  LLM judgement, not ground truth) can push the band the wrong way for one
  question.
- "Harder" and "simpler" are the question-generating LLM's own interpretation
  of the instruction, not a calibrated difficulty scale — there's no
  guarantee question N+1 is *exactly* one notch harder than question N, only
  that the model was asked to aim that way.
- The thresholds (`ADAPTIVE_LOW`/`ADAPTIVE_HIGH`/`ADAPTIVE_WINDOW`) are design
  parameters, not learned from data — they're a reasonable starting point to
  tune once real sessions are available (see Rollout step 2).
