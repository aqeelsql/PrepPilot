"""
Adaptive difficulty: always on. Pick the next question's difficulty band
(low/mid/high) from the candidate's recent Content scores, turn that band
into one instruction line appended to the question-generation prompt, and
(for low/high) have the question judge verify the generated question
actually matches that band — see question_gen/judge.py.

Pure functions only — no DB, no network, no LLM calls. See
docs/adaptive_difficulty.md for the full picture (the band rule, the
difficulty check, retries, the stored trace, limits).

Config (thresholds/window/wait/retries) is read live from the environment
(not cached at import time), the same pattern question_gen/judge.py uses for
QUESTION_JUDGE_ENABLED — so it can be adjusted between sessions/tests
without a restart. Invalid values silently fall back to the defaults below;
this module never raises. There is no on/off/shadow switch: fail-open
(interview/service.py._adaptive_plan) is a safety fallback for errors or an
unresolved pending score, not a configurable mode.
"""

import os

LOW, MID, HIGH = "low", "mid", "high"
BANDS = (LOW, MID, HIGH)

_INSTRUCTIONS = {
    LOW: "The candidate is struggling. Ask a simpler, more guided question on the same topic, or a clarifying one.",
    MID: "The candidate is doing fine. Ask a question of similar difficulty on a new topic.",
    HIGH: "The candidate is strong. Ask a harder question with a trade-off, or probe deeper into their last answer.",
}

# What the question judge checks a LOW/HIGH-band question against (MID is
# never checked — see judge.generate_checked_question).
DIFFICULTY_DEFINITIONS = {
    LOW: "a single concept, definition, guided or clarifying question. No multi-step scenario, no trade-off.",
    HIGH: "a scenario, trade-off or deeper probe that needs reasoning and justification across more than one consideration.",
}

# First question: no score exists yet, so the band comes from the chosen
# starting difficulty instead. Unknown/missing values default to Medium.
START_DIFFICULTY_BAND = {"easy": LOW, "medium": MID, "hard": HIGH}
DEFAULT_START_DIFFICULTY = "medium"
START_DIFFICULTY_LABELS = {"easy": "Easy", "medium": "Medium", "hard": "Hard"}

MAX_ANSWER_SUMMARY_CHARS = 300


def _env_float(name, default):
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return float(default)


def _env_int(name, default):
    try:
        value = int(os.getenv(name, default))
        return value if value > 0 else default
    except (TypeError, ValueError):
        return default


def low_threshold():
    return _env_float("ADAPTIVE_LOW", 50)


def high_threshold():
    return _env_float("ADAPTIVE_HIGH", 75)


def window_size():
    return _env_int("ADAPTIVE_WINDOW", 2)


def wait_seconds():
    value = _env_float("ADAPTIVE_WAIT_SECONDS", 2.0)
    return value if value >= 0 else 2.0


def max_difficulty_retries():
    return _env_int("ADAPTIVE_MAX_DIFFICULTY_RETRIES", 2)


def start_difficulty_band(start_difficulty):
    """Easy -> LOW, Medium -> MID, Hard -> HIGH. Missing/unknown -> MID."""
    return START_DIFFICULTY_BAND.get((start_difficulty or "").strip().lower(), MID)


def performance_band(content_scores, low=50, high=75, window=2):
    """Average of the last `window` non-null Content scores -> LOW/MID/HIGH,
    or None when there are none (caller should then use the start-difficulty
    band). Exactly `low` is MID; exactly `high` is HIGH."""
    scores = [s for s in content_scores if s is not None][-window:]
    if not scores:
        return None
    avg = sum(scores) / len(scores)
    if avg < low:
        return LOW
    return HIGH if avg >= high else MID


def _truncate(text):
    text = (text or "").strip()
    if len(text) <= MAX_ANSWER_SUMMARY_CHARS:
        return text
    return text[:MAX_ANSWER_SUMMARY_CHARS].rsplit(" ", 1)[0] + "..."


def build_adaptive_context(band, last_question=None, last_answer_summary=None):
    """The band's instruction, plus the previous question and a short answer
    summary when given. An unrecognised band falls back to MID's wording."""
    lines = [_INSTRUCTIONS.get(band, _INSTRUCTIONS[MID])]
    if last_question:
        lines.append(f"Previous question: {last_question.strip()}")
    if last_answer_summary:
        lines.append(f"Candidate's last answer (summary): {_truncate(last_answer_summary)}")
    return "\n".join(lines)


_BAND_PHRASE = {LOW: "simpler question", MID: "same level", HIGH: "harder question"}


def wording(trace, difficulty_check):
    """The one-line, user-facing sentence for a question's adaptive decision
    — see docs/adaptive_difficulty.md. Pure function of the stored
    `adaptive_trace` / `difficulty_check`; callers (interview screen, report,
    admin) must show this text as-is, never recompute it themselves. None
    for a question stored before this field existed (no trace at all)."""
    if not trace:
        return None

    if trace.get("is_first_question"):
        label = START_DIFFICULTY_LABELS.get(trace.get("start_difficulty"), START_DIFFICULTY_LABELS[DEFAULT_START_DIFFICULTY])
        return f"Starting difficulty: {label} (your choice)."

    if not trace.get("applied"):
        return "Adaptive difficulty: same level (no score yet)."

    band = trace.get("band")
    phrase = _BAND_PHRASE.get(band, "same level")
    if trace.get("average") is None:
        # No evaluated answer yet to average — band fell back to the
        # session's start-difficulty band (see _adaptive_plan), which is
        # not necessarily "mid". Still name the real band, just without a
        # percentage to back it; the difficulty-check suffix below still
        # applies the same way.
        base = f"Adaptive difficulty: {phrase} (no score yet)."
    else:
        pct = round(trace["average"])
        base = f"Adaptive difficulty: {phrase}, because your last answers averaged {pct}%."

    status = (difficulty_check or {}).get("status")
    if band != MID and status not in (None, "not_checked"):
        if status == "passed":
            base += " Difficulty check: passed (scenario question)." if band == HIGH else " Difficulty check: passed."
        elif status == "passed_after_retry":
            retries = (difficulty_check or {}).get("retries", 1)
            base += f" Difficulty check: passed after {retries} {'retry' if retries == 1 else 'retries'}."
        elif status == "mismatch_accepted":
            base += " Difficulty check: not met, relevance was prioritised."
        # "unavailable": no suffix — the judge's difficulty verdict failed
        # open silently, same as if it had never been asked.
    return base
