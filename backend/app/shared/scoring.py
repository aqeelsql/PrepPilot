"""
Pure per-answer and per-session scoring: no DB, no network, no randomness.
`score_answer` turns raw measurements (transcript, audio, vision, LLM
evaluation) into normalised 0-100 scores plus a full breakdown of how each
was reached. It's the single score record the adaptive-difficulty step will
consume later, so every score carries an explicit `coverage`.

Missing-data rule: a null component is dropped and the remaining weights are
rescaled to sum to 1; `coverage` is the original weight that was available.
Below MIN_COVERAGE the combined score is null ("insufficient data").

Overall gate: an answer's Overall is forced to K.GATED_OVERALL_VALUE (default
0) when Content is 0, the evaluator flagged off_topic (or relevance <= 1), or
the local non-answer rule fired — see `gate_reason` in `score_answer`'s
output. Content/Communication/Confidence are never touched by this gate.
Never fires when Content is None (skipped/failed/pending evaluation): those
keep the ordinary renormalised Overall, flagged `contentEvaluated: False`.

Session Overall (`summarize_session`) is the mean of the per-answer Overall
values that are not None — a gated answer's 0 counts toward that mean like
any other value; an unevaluated answer's None is excluded, not treated as 0.
`answers_counted` / `gated_answers` report how many answers went into that
mean and how many of them were gated.
"""

from dataclasses import asdict, dataclass, field, fields
from statistics import mean, pstdev

from . import scoring_constants as K

# ---- curve helpers ---------------------------------------------------------


def lin_up(x, lo, hi):
    if x <= lo:
        return 0.0
    if x >= hi:
        return 100.0
    return 100.0 * (x - lo) / (hi - lo)


def lin_down(x, good, bad):
    if x <= good:
        return 100.0
    if x >= bad:
        return 0.0
    return 100.0 * (bad - x) / (bad - good)


def trap(x, a, b, c, d):
    if x <= a or x >= d:
        return 0.0
    if b <= x <= c:
        return 100.0
    if x < b:
        return 100.0 * (x - a) / (b - a)
    return 100.0 * (d - x) / (d - c)


def rating_to_score(rating):
    return (rating - 1) / 4 * 100


def combine(component_scores, weights):
    """Weighted mean over the non-null components, rescaled to their weight.
    Returns (score | None, coverage)."""
    available = {name: weight for name, weight in weights.items() if component_scores.get(name) is not None}
    # round() so float sums like 0.15+0.10+0.10+0.10+0.10 compare exactly.
    coverage = round(sum(available.values()), 6)
    if coverage < K.MIN_COVERAGE or coverage == 0:
        return None, coverage
    score = sum(component_scores[name] * weight for name, weight in available.items()) / coverage
    return score, coverage


# ---- per-answer --------------------------------------------------------------


@dataclass
class AnswerInputs:
    """Raw measurements for one answer; None = not measured."""

    word_count: int = 0
    non_answer: bool = False  # local transcript rule (empty, < 5 words, "I don't know")
    wpm: float | None = None
    filler_rate: float | None = None  # per 100 words
    pause_rate: float | None = None  # long pauses per speaking minute
    hedge_rate: float | None = None  # per 100 words
    latency_s: float | None = None
    pitch_st: float | None = None  # pitch std, semitones
    energy_cv: float | None = None  # RMS std / mean
    voiced_s: float | None = None
    loudness_dbfs: float | None = None
    eye_contact_ratio: float | None = None  # 0..1, this answer only
    blink_rate_sub: float | None = None  # 0..1
    brow_tension_sub: float | None = None  # 0..1
    posture_flags_per_min: float | None = None
    # Camera behaviour episodes for this answer, e.g. {"gaze_away": {"count", "total_ms"}}.
    vision_events: dict | None = None
    evaluation: dict | None = None  # question_gen.evaluator result (status ok|skipped|failed|pending)
    flags: list = field(default_factory=list)

    def to_doc(self):
        """Storable form (without the evaluation, which lives on its own field)."""
        doc = asdict(self)
        doc.pop("evaluation")
        return doc

    @classmethod
    def from_doc(cls, doc, evaluation=None):
        known = {f.name for f in fields(cls)}
        return cls(**{key: value for key, value in (doc or {}).items() if key in known}, evaluation=evaluation)


def _round(value, digits=1):
    if value is None:
        return None
    return round(value) if digits == 0 else round(value, digits)  # digits=0 -> int


def _component_scores(inputs, evaluation_ok, non_answer):
    """{name: (raw, score)} for every B2 row."""
    i = inputs
    rates_ok = i.word_count >= K.MIN_WORDS_FOR_RATES
    vocal = None
    if i.voiced_s is not None and i.voiced_s >= K.MIN_VOICED_SECONDS_FOR_VOCAL and i.pitch_st is not None and i.energy_cv is not None:
        vocal = K.VOCAL_PITCH_WEIGHT * lin_up(i.pitch_st, *K.VOCAL_PITCH_ST_LO_HI) + K.VOCAL_ENERGY_WEIGHT * lin_up(i.energy_cv, *K.VOCAL_ENERGY_CV_LO_HI)
    calm = None
    if i.blink_rate_sub is not None and i.brow_tension_sub is not None:
        nervous = (K.CALM_BLINK_WEIGHT * i.blink_rate_sub + K.CALM_BROW_WEIGHT * i.brow_tension_sub) / (K.CALM_BLINK_WEIGHT + K.CALM_BROW_WEIGHT)
        calm = 100 * (1 - nervous)
    clarity = None
    if non_answer:
        clarity = 0.0  # a non-answer has nothing to be clear about
    elif evaluation_ok:
        clarity = rating_to_score(i.evaluation["clarity"])

    return {
        "s_pace": (i.wpm, _apply(i.wpm, trap, *K.PACE_TRAP, enabled=rates_ok)),
        "s_fill": (i.filler_rate, _apply(i.filler_rate, lin_down, *K.FILLER_RATE_GOOD_BAD, enabled=rates_ok)),
        "s_pause": (i.pause_rate, _apply(i.pause_rate, lin_down, *K.PAUSE_RATE_GOOD_BAD, enabled=rates_ok)),
        "s_vocal": ({"pitch_st": i.pitch_st, "energy_cv": i.energy_cv, "voiced_s": i.voiced_s}, vocal),
        "s_loud": (i.loudness_dbfs, _apply(i.loudness_dbfs, lin_up, *K.LOUDNESS_DBFS_LO_HI)),
        "s_lat": (i.latency_s, _apply(i.latency_s, lin_down, *K.LATENCY_GOOD_BAD_S)),
        "s_hedge": (i.hedge_rate, _apply(i.hedge_rate, lin_down, *K.HEDGE_RATE_GOOD_BAD, enabled=rates_ok)),
        "s_len": (i.word_count, 0.0 if non_answer else trap(i.word_count, *K.LENGTH_TRAP)),
        "s_clarity": (i.evaluation.get("clarity") if i.evaluation else None, clarity),
        "s_eye": (i.eye_contact_ratio, _apply(i.eye_contact_ratio, lin_up, *K.EYE_RATIO_LO_HI)),
        "s_calm": ({"blink_rate": i.blink_rate_sub, "brow_tension": i.brow_tension_sub}, calm),
        "s_post": (i.posture_flags_per_min, _apply(i.posture_flags_per_min, lin_down, *K.POSTURE_FLAGS_PER_MIN_GOOD_BAD)),
    }


def _apply(value, curve, *params, enabled=True):
    """Curve score, or None when the measurement is missing or not usable."""
    return curve(value, *params) if enabled and value is not None else None


def _content(evaluation, evaluation_ok, non_answer):
    if non_answer:
        return 0.0, {}
    if not evaluation_ok:
        return None, {}
    rows = {name: rating_to_score(evaluation[name]) for name in K.CONTENT_WEIGHTS}
    content = sum(rows[name] * weight for name, weight in K.CONTENT_WEIGHTS.items())
    if evaluation["off_topic"] or evaluation["relevance"] <= 1:
        content = min(content, K.OFF_TOPIC_CONTENT_CAP)
    return content, rows


def score_answer(inputs: AnswerInputs) -> dict:
    evaluation = inputs.evaluation
    status = (evaluation or {}).get("status")
    evaluation_ok = status == "ok"
    non_answer = inputs.non_answer or bool(evaluation_ok and evaluation.get("non_answer"))

    flags = list(dict.fromkeys(inputs.flags))
    if inputs.eye_contact_ratio is None:
        flags.append("vision_missing")
    if inputs.voiced_s is None:
        flags.append("audio_missing")
    if non_answer:
        flags.append("non_answer")
    if status == "failed":
        flags.append("evaluation_failed")
    flags = list(dict.fromkeys(flags))

    component_rows = _component_scores(inputs, evaluation_ok, non_answer)
    component_scores = {name: score for name, (_raw, score) in component_rows.items()}

    content, content_rows = _content(evaluation, evaluation_ok, non_answer)
    communication, communication_coverage = combine(component_scores, K.COMMUNICATION_WEIGHTS)
    if non_answer:
        communication = 0.0  # nothing was communicated; coverage still reported
    confidence, confidence_coverage = combine(component_scores, K.CONFIDENCE_WEIGHTS)
    overall, overall_coverage = combine({"content": content, "communication": communication, "confidence": confidence}, K.OVERALL_WEIGHTS)

    # Overall gate: a non-answer or an off-topic/zero-content answer must not
    # let a fluent, calm delivery carry Overall — Communication/Confidence
    # stay as computed (and visible) so the candidate still sees delivery
    # feedback; only Overall is forced to the gated value. Never fires when
    # Content is None (skipped/failed/pending): those keep today's
    # renormalised Overall, gated or not is simply unknown without content.
    if non_answer:
        gate_reason = "non_answer"
    elif evaluation_ok and (evaluation["off_topic"] or evaluation["relevance"] <= 1):
        gate_reason = "off_topic"
    elif evaluation_ok and content == 0:
        gate_reason = "content_zero"
    else:
        gate_reason = None
    overall_gated = gate_reason is not None
    if overall_gated:
        overall = K.GATED_OVERALL_VALUE

    composites = {
        "communication": (K.COMMUNICATION_WEIGHTS, communication_coverage),
        "confidence": (K.CONFIDENCE_WEIGHTS, confidence_coverage),
    }
    components = {}
    for name, (raw, score) in component_rows.items():
        weight = {composite: weights[name] for composite, (weights, _cov) in composites.items() if name in weights}
        contribution = {
            composite: _round(score * weights[name] / coverage) if score is not None and coverage >= K.MIN_COVERAGE else None
            for composite, (weights, coverage) in composites.items()
            if name in weights
        }
        components[name] = {"raw": raw if isinstance(raw, dict) else _round(raw, 2), "score": _round(score), "weight": weight, "contribution": contribution}
    for name, score in content_rows.items():
        components[name] = {
            "raw": evaluation[name],
            "score": _round(score),
            "weight": {"content": K.CONTENT_WEIGHTS[name]},
            "contribution": {"content": _round(score * K.CONTENT_WEIGHTS[name])},
        }

    return {
        "content": _round(content, 0),
        "communication": _round(communication, 0),
        "confidence": _round(confidence, 0),
        "overall": _round(overall, 0),
        "coverage": {"communication": communication_coverage, "confidence": confidence_coverage, "overall": overall_coverage},
        "provisional": status == "pending",
        "contentEvaluated": evaluation_ok,  # False for skipped/failed/pending: content was never actually judged
        "inputs_used": {
            "camera": inputs.eye_contact_ratio is not None,
            "microphone": inputs.voiced_s is not None,
            "content_evaluated": evaluation_ok,
        },
        "overall_gated": overall_gated,
        "gate_reason": gate_reason,
        "components": components,
        "flags": flags,
        "events": inputs.vision_events or {},
        "evaluation": evaluation,
        "difficulty_used": None,  # reserved for adaptive difficulty
        "next_difficulty": None,  # reserved for adaptive difficulty
    }


# ---- per-session -------------------------------------------------------------

# Written on every session scored by this module. Sessions without it are
# from before real scoring: their confidence/communication/answerQuality/
# overall numbers were random, so readers must treat them as unavailable.
SCORING_VERSION = 1
SCORED_SESSION_FIELDS = ("confidenceScore", "communicationScore", "answerQuality", "overallScore", "confidenceVariation")


def session_score(session, field_name):
    """A session's score field, or None for pre-scoring (random) sessions."""
    if field_name in SCORED_SESSION_FIELDS and not session.get("scoringVersion"):
        return None
    return session.get(field_name)

COMPONENT_LABELS = {
    "s_fill": "Filler words",
    "s_pause": "Long pauses",
    "s_pace": "Speaking pace",
    "s_vocal": "Vocal variety",
    "s_clarity": "Answer clarity",
    "s_len": "Answer length",
    "s_lat": "Response latency",
    "s_hedge": "Hedging",
    "s_loud": "Loudness",
    "s_eye": "Eye contact",
    "s_calm": "Calmness",
    "s_post": "Posture",
}
COMPONENT_RECOMMENDATIONS = {
    "s_fill": "Cut filler words: pause silently instead of saying 'um', 'like' or 'you know'.",
    "s_pause": "Reduce long pauses: outline the answer (point, example, result) before you start speaking.",
    "s_pace": f"Adjust your pace toward {K.PACE_WPM_LOW}-{K.PACE_WPM_HIGH} words per minute.",
    "s_vocal": "Vary your pitch and emphasis so the key points of your answer stand out.",
    "s_clarity": "Structure each answer: state your point, give one concrete example, close with the result.",
    "s_len": f"Aim for answers of roughly {K.LENGTH_TRAP[1]}-{K.LENGTH_TRAP[2]} words: enough detail without rambling.",
    "s_lat": "Start answering sooner; a short 'let me think' is fine, then begin.",
    "s_hedge": "Replace hedges like 'I think' or 'maybe' with direct statements you can back up.",
    "s_loud": "Speak a little louder or move closer to the microphone.",
    "s_eye": "Look at the camera while you answer, not at the screen.",
    "s_calm": "Slow down and breathe between points; it reads as calm and in control.",
    "s_post": "Sit upright and stay centred in the frame.",
}


_RECOMMENDATION_BY_LABEL = {COMPONENT_LABELS[name]: text for name, text in COMPONENT_RECOMMENDATIONS.items()}
CONTENT_AREA_RECOMMENDATION = "Review the key points the report says you missed and practise covering them out loud."


def recommendation_for_area(area):
    """Template sentence for a stored weak area (by its label)."""
    if area == "Answer content":
        return CONTENT_AREA_RECOMMENDATION
    return _RECOMMENDATION_BY_LABEL.get(area, CONTENT_AREA_RECOMMENDATION)


def _mean_or_none(values):
    values = [value for value in values if value is not None]
    return mean(values) if values else None


def _unique(items, limit):
    seen, out = set(), []
    for item in items:
        key = item.strip().lower()
        if item and key not in seen:
            seen.add(key)
            out.append(item.strip())
        if len(out) == limit:
            break
    return out


def summarize_session(answer_scores, wpms=()):
    """answer_scores: score_answer() outputs for every answered question, in
    order. Session score = mean of the non-null per-answer scores."""
    def series(key):
        return [scores.get(key) for scores in answer_scores]

    confidences = [value for value in series("confidence") if value is not None]
    evaluated = [scores for scores in answer_scores if (scores.get("evaluation") or {}).get("status") == "ok"]
    component_means = {
        name: _mean_or_none([(scores.get("components") or {}).get(name, {}).get("score") for scores in answer_scores])
        for name in COMPONENT_LABELS
    }
    overall_series = series("overall")
    return {
        "content": _round(_mean_or_none(series("content")), 0),
        "communication": _round(_mean_or_none(series("communication")), 0),
        "confidence": _round(_mean_or_none(series("confidence")), 0),
        "overall": _round(_mean_or_none(overall_series), 0),
        # Of the answers whose Overall counted toward the mean above, how many
        # were gated to K.GATED_OVERALL_VALUE (content_zero / off_topic / non_answer).
        "answers_counted": sum(1 for value in overall_series if value is not None),
        "gated_answers": sum(1 for scores in answer_scores if scores.get("overall_gated")),
        # Std of per-answer Confidence, in points (needs >= 2 answers).
        "confidence_variation": _round(pstdev(confidences), 1) if len(confidences) >= 2 else None,
        "wpm": _round(_mean_or_none(list(wpms)), 0),
        "provisional": any(scores.get("provisional") for scores in answer_scores),
        "evaluation_averages": {
            name: _round(_mean_or_none([scores["evaluation"][name] for scores in evaluated]), 1)
            for name in ("relevance", "correctness", "completeness", "clarity")
        },
        "evaluated_count": len(evaluated),
        "component_means": {name: _round(value) for name, value in component_means.items()},
    }


def session_feedback(answer_scores, component_means):
    """Evaluation-derived strengths / weaknesses / recommendations / weak
    areas — no extra LLM call, no fixed text. Empty lists (and
    enough_data=False) with fewer than MIN_EVALUATED_ANSWERS_FOR_SUMMARY
    evaluated answers."""
    evaluated = [scores for scores in answer_scores if (scores.get("evaluation") or {}).get("status") == "ok" and scores.get("content") is not None]
    weak_components = sorted(
        (name for name, value in component_means.items() if value is not None and value < K.WEAK_COMPONENT_THRESHOLD),
        key=lambda name: component_means[name],
    )
    weak_areas = [
        {
            "area": COMPONENT_LABELS[name],
            "severity": "critical" if component_means[name] < K.CRITICAL_COMPONENT_THRESHOLD else "warning",
            "description": f"{COMPONENT_LABELS[name]} averaged {round(component_means[name])}/100 this session.",
        }
        for name in weak_components[:2]
    ]
    if len(evaluated) < K.MIN_EVALUATED_ANSWERS_FOR_SUMMARY:
        return {"enough_data": False, "strengths": [], "weaknesses": [], "recommendations": [], "weak_areas": weak_areas}

    by_content = sorted(evaluated, key=lambda scores: scores["content"])
    strengths = _unique([item for scores in reversed(by_content[-3:]) for item in scores["evaluation"].get("strengths", [])], 4)
    lowest = by_content[:3]
    weaknesses = _unique([item for scores in lowest for item in scores["evaluation"].get("gaps", [])], 4)
    recommendations = _unique([f"Cover {item[0].lower() + item[1:]}" if item else item for scores in lowest for item in scores["evaluation"].get("key_points_missed", [])], 3)
    if weak_components:
        recommendations.append(COMPONENT_RECOMMENDATIONS[weak_components[0]])

    mean_content = mean(scores["content"] for scores in evaluated)
    if mean_content < K.WEAK_COMPONENT_THRESHOLD and weaknesses:
        weak_areas.insert(
            0,
            {
                "area": "Answer content",
                "severity": "critical" if mean_content < K.CRITICAL_COMPONENT_THRESHOLD else "warning",
                "description": weaknesses[0],
            },
        )
    return {"enough_data": True, "strengths": strengths, "weaknesses": weaknesses, "recommendations": recommendations, "weak_areas": weak_areas[:3]}
