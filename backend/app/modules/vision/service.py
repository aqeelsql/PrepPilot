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

# ---- tunable thresholds (tune after testing against real webcam sessions) ----
# Posture score starts at 100 and loses this many points per flagged window,
# floored at 0 — a handful of brief drifts barely move the score, sustained
# drift tanks it.
POSTURE_PENALTY_PER_FLAG = 4
MIN_POSTURE_SCORE = 0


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
        "nervousness_subscores": payload.get("nervousness_subscores") or {},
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
        "windowCount": window_count,
    }


def clear_session(session_id: str) -> None:
    repository.clear_session(session_id)
