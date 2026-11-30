"""
Adaptive difficulty: pick the next question's difficulty band (low/mid/high)
from the candidate's recent Content scores, and turn that band into one
instruction line appended to the question-generation prompt.

Pure functions only — no DB, no network, no LLM calls. See
docs/adaptive_difficulty.md for the full picture (modes, rollout, limits).

Config is read live from the environment (not cached at import time), the
same pattern question_gen/judge.py uses for QUESTION_JUDGE_ENABLED — so it
can be flipped between sessions/tests without a restart. Invalid values
silently fall back to the defaults below; this module never raises.
"""

import os

LOW, MID, HIGH = "low", "mid", "high"
BANDS = (LOW, MID, HIGH)

_INSTRUCTIONS = {
    LOW: "The candidate is struggling. Ask a simpler, more guided question on the same topic, or a clarifying one.",
    MID: "The candidate is doing fine. Ask a question of similar difficulty on a new topic.",
    HIGH: "The candidate is strong. Ask a harder question with a trade-off, or probe deeper into their last answer.",
}

# First question: no score exists yet, so the band comes from the chosen
# starting difficulty instead. Unknown/missing values default to Medium.
START_DIFFICULTY_BAND = {"easy": LOW, "medium": MID, "hard": HIGH}
DEFAULT_START_DIFFICULTY = "medium"

MAX_ANSWER_SUMMARY_CHARS = 300

MODE_OFF, MODE_SHADOW, MODE_ON = "off", "shadow", "on"
_MODES = (MODE_OFF, MODE_SHADOW, MODE_ON)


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


def mode():
    """off (default) | shadow | on. Anything else (unset, typo) is off."""
    value = (os.getenv("ADAPTIVE_MODE") or MODE_OFF).strip().lower()
    return value if value in _MODES else MODE_OFF


def low_threshold():
    return _env_float("ADAPTIVE_LOW", 50)


def high_threshold():
    return _env_float("ADAPTIVE_HIGH", 75)


def window_size():
    return _env_int("ADAPTIVE_WINDOW", 2)


def wait_seconds():
    value = _env_float("ADAPTIVE_WAIT_SECONDS", 2.0)
    return value if value >= 0 else 2.0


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
