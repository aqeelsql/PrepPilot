from ...database import get_db
from ...shared.utils import now_utc


def log_llm_usage(entry: dict) -> None:
    """One row per LLM call in `llm_usage_logs` (model, purpose, tokens,
    latency, success). Logging must never break the caller — a missing DB
    (e.g. unit tests, scripts) just skips the row."""
    try:
        get_db().llm_usage_logs.insert_one({**entry, "createdAt": now_utc()})
    except Exception as error:
        print(f"[LLM Usage] Not logged: {type(error).__name__}: {error}")


def log_question_judgement(record: dict) -> None:
    """One row per question-judge attempt in `question_judgements`
    (rejected questions' text included), plus the loop's exhausted/fallback
    outcome rows. Developer-facing only; never breaks the interview."""
    try:
        get_db().question_judgements.insert_one({**record, "created_at": now_utc()})
    except Exception as error:
        print(f"[Question Judge] Judgement not stored: {type(error).__name__}: {error}")
