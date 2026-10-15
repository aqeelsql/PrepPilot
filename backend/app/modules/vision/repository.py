"""
In-process, in-memory accumulator of per-session vision_summary windows,
mirroring voice/pcm_store.py's hand-off pattern: the frontend POSTs a new
summary every ~5-10s over the lifetime of an interview session (a separate
HTTP request each time, not one long-lived connection), so the running
aggregate has to live somewhere outside any single request's scope.

No MongoDB collection — like the live-only trackers in voice/live_tracker.py,
this is coaching-session-scoped data, not something that needs to survive a
server restart. The durable output (eyeContactScore/postureScore/
emotionDistribution) is written onto the interviewsessions document by
interview.service once computed, same as voice's batch analysis results.
"""

import threading

_lock = threading.Lock()
_sessions: dict[str, dict] = {}


def _new_accumulator() -> dict:
    return {
        "window_count": 0,
        "eye_contact_sum": 0.0,
        "eyes_closed_sum": 0.0,
        "nervousness_sum": 0.0,
        "posture_flag_total": 0,
        "subscore_sums": {"blink_rate": 0.0, "brow_tension": 0.0, "gaze_aversion": 0.0},
        "expression_counts": {"neutral": 0.0, "confident": 0.0, "nervous": 0.0, "stressed": 0.0},
    }


def _copy(accumulator: dict) -> dict:
    return dict(
        accumulator,
        expression_counts=dict(accumulator["expression_counts"]),
        subscore_sums=dict(accumulator["subscore_sums"]),
    )


def add_window(session_id: str, window: dict) -> dict:
    """Folds one vision_summary window into the session's running totals and
    returns the updated accumulator (a copy, safe to read without the lock)."""
    with _lock:
        accumulator = _sessions.setdefault(str(session_id), _new_accumulator())
        accumulator["window_count"] += 1
        accumulator["eye_contact_sum"] += window["eye_contact_ratio"]
        accumulator["eyes_closed_sum"] += window["eyes_closed_ratio"]
        accumulator["nervousness_sum"] += window["nervousness_score"]
        accumulator["posture_flag_total"] += window["posture_flag_count"]
        for name, value in window["nervousness_subscores"].items():
            accumulator["subscore_sums"][name] += value
        for expression, ratio in window["expression_distribution"].items():
            if expression in accumulator["expression_counts"]:
                accumulator["expression_counts"][expression] += ratio
        return _copy(accumulator)


def get_accumulator(session_id: str) -> dict | None:
    with _lock:
        accumulator = _sessions.get(str(session_id))
        return _copy(accumulator) if accumulator else None


def clear_session(session_id: str) -> None:
    with _lock:
        _sessions.pop(str(session_id), None)
