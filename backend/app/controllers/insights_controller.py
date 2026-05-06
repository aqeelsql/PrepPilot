from flask import jsonify, request

from ..models.interview_model import InterviewSessionModel
from ..utils import now_utc


def _avg(values):
    values = [value for value in values if isinstance(value, (int, float))]
    return round(sum(values) / len(values)) if values else 0


def _status_from_value(value, high_is_good=True):
    if high_is_good:
        if value >= 75:
            return "good"
        if value >= 55:
            return "improving"
        return "critical"
    if value <= 5:
        return "good"
    if value <= 10:
        return "improving"
    return "critical"


def get_insights():
    sessions = list(
        InterviewSessionModel.collection()
        .find({"userId": request.user["_id"], "status": "completed"})
        .sort("createdAt", -1)
        .limit(10)
    )
    ordered = list(reversed(sessions))
    avg_eye_contact = _avg([session.get("eyeContactScore", 0) for session in ordered])
    avg_filler_words = _avg([session.get("fillerWordCount", 0) for session in ordered])
    avg_confidence = _avg([session.get("confidenceScore", 0) for session in ordered])
    variance = (
        round(sum(((session.get("confidenceScore", 0) - avg_confidence) ** 2 for session in ordered)) / len(ordered) / 100, 2)
        if ordered
        else 0
    )

    weak_areas = []
    for session in sessions:
        for area in session.get("weakAreas") or []:
            weak_areas.append(
                {
                    "title": area.get("area", "Interview skill"),
                    "description": area.get("description", ""),
                    "recommendation": "Practice pausing silently instead of saying filler phrases."
                    if "filler" in area.get("area", "").lower()
                    else "Prepare a clearer STAR story structure before answering.",
                    "severity": area.get("severity", "warning"),
                }
            )

    if not weak_areas:
        weak_areas = [
            {
                "title": "Answer structure",
                "description": "No completed interviews yet, so insights will become personalized after practice.",
                "recommendation": "Start with a mock interview to establish a baseline.",
                "severity": "warning",
            }
        ]

    return jsonify(
        {
            "indicators": [
                {
                    "area": "Eye Contact",
                    "status": _status_from_value(avg_eye_contact),
                    "value": f"{avg_eye_contact}%",
                    "trend": (ordered[-1].get("eyeContactScore", 0) - ordered[0].get("eyeContactScore", 0)) if len(ordered) >= 2 else 0,
                    "description": "Average eye contact score from recent sessions.",
                },
                {
                    "area": "Filler Words",
                    "status": _status_from_value(avg_filler_words, False),
                    "value": avg_filler_words,
                    "trend": (ordered[-1].get("fillerWordCount", 0) - ordered[0].get("fillerWordCount", 0)) if len(ordered) >= 2 else 0,
                    "description": "Average filler words per interview.",
                },
                {
                    "area": "Confidence Volatility",
                    "status": "good" if variance <= 0.35 else "improving" if variance <= 0.75 else "critical",
                    "value": variance,
                    "trend": 0,
                    "description": "How much confidence varies across recent interviews.",
                },
            ],
            "trends": {
                "eyeContact": [{"session": index + 1, "value": session.get("eyeContactScore", 0)} for index, session in enumerate(ordered)],
                "fillerWords": [{"session": index + 1, "count": session.get("fillerWordCount", 0)} for index, session in enumerate(ordered)],
                "confidenceVolatility": [
                    {
                        "session": index + 1,
                        "variance": round((session.get("confidenceScore", 0) - avg_confidence) / 100, 2),
                    }
                    for index, session in enumerate(ordered)
                ],
            },
            "weaknesses": weak_areas[:6],
            "lastUpdated": now_utc().isoformat(),
        }
    )
