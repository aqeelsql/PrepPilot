"""
Aggregates client-side MediaPipe FaceLandmarker vision_summary windows (see
models.py for the exact shape) into per-session scores that match the scale
the rest of the app already uses for eyeContactScore/postureScore/
emotionDistribution (interview/repository.py's InterviewSessionRepository
defaults). All numbers here are explainable heuristics derived from
head-orientation/blendshape geometry — never a trained emotion classifier,
and never a psychological/clinical claim.
"""

from ...shared.errors import BadRequestError
from . import repository

EXPRESSIONS = ("neutral", "confident", "nervous", "stressed")
NERVOUSNESS_SUBSCORES = ("blink_rate", "brow_tension", "gaze_aversion")

# ---- tunable thresholds (tune after testing against real webcam sessions) ----
# Posture score starts at 100 and loses this many points per sustained drift
# (the tracker counts one per drift held >= ~3 s, not one per frame),
# floored at 0 — a handful of drifts barely move the score.
POSTURE_PENALTY_PER_FLAG = 4
MIN_POSTURE_SCORE = 0

# ---- per-answer camera summary (sent with each answer submission) ---------
EPISODE_TYPES = ("gaze_away", "face_lost", "posture_drift")
MIN_ANSWER_FRAMES = 10  # ~1.5 s of visible face; fewer is too little to score
ANSWER_RATIO_FIELDS = ("eye_contact_ratio", "eyes_closed_ratio", "nervousness_score", "face_visible_ratio")


def _ratio(value):
    """A 0..1 ratio, or None when it isn't one (no clamping: an out-of-range
    value means the payload is wrong, not that it should be nudged)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        return None
    return float(value)


def _count(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return value


def validate_answer_vision(payload):
    """Per-answer camera summary from the browser tracker
    (visionSessionTracker.takeAnswerSummary) -> normalised dict, or None
    when it's missing, malformed or covers too little face time. None means
    "no camera data" (flag vision_missing); defaults are never filled in."""
    if not isinstance(payload, dict):
        return None
    frames = _count(payload.get("frames_sampled"))
    duration_ms = _count(payload.get("duration_ms"))
    if frames is None or frames < MIN_ANSWER_FRAMES or not duration_ms:
        return None

    ratios = {field: _ratio(payload.get(field)) for field in ANSWER_RATIO_FIELDS}
    raw_subscores = payload.get("nervousness_subscores")
    subscores = {name: _ratio((raw_subscores or {}).get(name)) for name in NERVOUSNESS_SUBSCORES} if isinstance(raw_subscores, dict) else {}
    posture_drifts = _count(payload.get("posture_drift_count"))
    raw_events = payload.get("events")
    if None in ratios.values() or len(subscores) != len(NERVOUSNESS_SUBSCORES) or None in subscores.values() or posture_drifts is None or not isinstance(raw_events, dict):
        return None

    events = {}
    for name in EPISODE_TYPES:
        event = raw_events.get(name)
        count = _count((event or {}).get("count")) if isinstance(event, dict) else None
        total_ms = _count((event or {}).get("total_ms")) if isinstance(event, dict) else None
        if count is None or total_ms is None:
            return None
        events[name] = {"count": int(count), "total_ms": round(total_ms)}

    expressions = payload.get("expression_distribution") if isinstance(payload.get("expression_distribution"), dict) else {}
    return {
        "question_index": payload.get("question_index") if isinstance(payload.get("question_index"), int) else None,
        "duration_ms": round(duration_ms),
        "frames_sampled": int(frames),
        **ratios,
        "nervousness_subscores": subscores,
        "posture_drift_count": int(posture_drifts),
        "posture_drifts_per_min": posture_drifts / (duration_ms / 60000.0),
        "expression_distribution": {name: _ratio(expressions.get(name)) or 0.0 for name in EXPRESSIONS},
        "events": events,
    }


def _clamp01(value) -> float:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, value))


def _validate_window(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise BadRequestError("vision_summary payload must be an object.")

    expression_distribution = payload.get("expression_distribution") or {}
    if not isinstance(expression_distribution, dict):
        raise BadRequestError("expression_distribution must be an object.")
    normalized_distribution = {expression: _clamp01(expression_distribution.get(expression, 0)) for expression in EXPRESSIONS}

    dominant_expression = payload.get("dominant_expression")
    if dominant_expression not in EXPRESSIONS:
        dominant_expression = max(normalized_distribution, key=normalized_distribution.get)

    subscores = payload.get("nervousness_subscores") or {}
    if not isinstance(subscores, dict):
        raise BadRequestError("nervousness_subscores must be an object.")

    try:
        posture_flag_count = max(0, int(payload.get("posture_flag_count", 0)))
    except (TypeError, ValueError):
        posture_flag_count = 0

    return {
        "window_start": payload.get("window_start"),
        "window_end": payload.get("window_end"),
        "frames_sampled": max(0, int(payload.get("frames_sampled", 0) or 0)),
        "eye_contact_ratio": _clamp01(payload.get("eye_contact_ratio")),
        "eyes_closed_ratio": _clamp01(payload.get("eyes_closed_ratio")),
        "dominant_expression": dominant_expression,
        "expression_distribution": normalized_distribution,
        "nervousness_score": _clamp01(payload.get("nervousness_score")),
        "nervousness_subscores": {name: _clamp01(subscores.get(name)) for name in NERVOUSNESS_SUBSCORES},
        "posture_flag_count": posture_flag_count,
    }


def record_summary(session_id: str, payload: dict) -> dict:
    window = _validate_window(payload)
    repository.add_window(session_id, window)
    return {"success": True}


def get_session_aggregate(session_id: str) -> dict | None:
    """Read-only rollup of everything recorded for this session so far.
    Returns None when no vision data has been recorded (e.g. the user
    declined camera access) so callers can fall back cleanly instead of
    reporting a fabricated zero score."""
    accumulator = repository.get_accumulator(session_id)
    if not accumulator or accumulator["window_count"] == 0:
        return None

    window_count = accumulator["window_count"]
    eye_contact_score = round((accumulator["eye_contact_sum"] / window_count) * 100)
    posture_score = max(MIN_POSTURE_SCORE, 100 - accumulator["posture_flag_total"] * POSTURE_PENALTY_PER_FLAG)
    nervousness_score = round((accumulator["nervousness_sum"] / window_count) * 100)

    expression_total = sum(accumulator["expression_counts"].values()) or 1.0
    emotion_distribution = {
        expression: round((accumulator["expression_counts"][expression] / expression_total) * 100) for expression in EXPRESSIONS
    }

    return {
        "eyeContactScore": eye_contact_score,
        "postureScore": posture_score,
        "emotionDistribution": emotion_distribution,
        "nervousnessScore": nervousness_score,
        "nervousnessSubscores": {
            name: round((accumulator["subscore_sums"][name] / window_count) * 100) for name in NERVOUSNESS_SUBSCORES
        },
        "windowCount": window_count,
    }


def clear_session(session_id: str) -> None:
    repository.clear_session(session_id)
