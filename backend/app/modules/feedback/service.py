from ...shared.utils import average, change, iso_date, now_utc
from ..interview import service as interview_service


# ---- dashboard -------------------------------------------------------

def get_dashboard_stats(user):
    sessions, total_interviews = interview_service.list_completed_sessions_for_user(user["_id"], limit=20)
    recent = sessions[:7]
    previous = sessions[7:14]

    stats = {
        "avgConfidence": average(recent, "confidenceScore"),
        "totalInterviews": total_interviews,
        "communicationScore": average(recent, "communicationScore"),
        "answerQuality": average(recent, "answerQuality"),
    }
    previous_stats = {
        "avgConfidence": average(previous, "confidenceScore"),
        "totalInterviews": len(previous),
        "communicationScore": average(previous, "communicationScore"),
        "answerQuality": average(previous, "answerQuality"),
    }

    confidence_trend = [
        {
            "date": iso_date(session.get("createdAt"))[5:10] if session.get("createdAt") else "",
            "score": session.get("confidenceScore", 0),
        }
        for session in reversed(recent)
    ]

    recent_interviews = [
        {
            "_id": str(session["_id"]),
            "jobRole": session.get("jobRole"),
            "mode": session.get("mode"),
            "createdAt": iso_date(session.get("createdAt")),
            "duration": session.get("duration", 0),
            "overallScore": session.get("overallScore", 0),
        }
        for session in sessions[:5]
    ]

    weak_areas = []
    for session in recent:
        weak_areas.extend(session.get("weakAreas") or [])
    if not weak_areas:
        weak_areas = [
            {
                "area": "First session",
                "severity": "warning",
                "description": "Complete an interview to unlock personalized weak-area insights.",
            }
        ]

    return {
        "user": {"name": user.get("fullName"), "email": user.get("email")},
        "stats": {
            **stats,
            "weeklyChanges": {
                "confidence": change(stats["avgConfidence"], previous_stats["avgConfidence"]),
                "interviews": len(recent) - previous_stats["totalInterviews"],
                "communication": change(stats["communicationScore"], previous_stats["communicationScore"]),
                "answerQuality": change(stats["answerQuality"], previous_stats["answerQuality"]),
            },
        },
        "confidenceTrend": confidence_trend,
        "recentInterviews": recent_interviews,
        "weakAreas": weak_areas[:5],
    }


# ---- history -----------------------------------------------------------

def list_history(user, page=1, limit=10, role="", mode="", search=""):
    page = max(int(page or 1), 1)
    limit = min(max(int(limit or 10), 1), 50)
    role = (role or "").strip()
    mode = (mode or "").strip()
    search = (search or "").strip()

    interviews, total = interview_service.list_completed_sessions_for_user(
        user["_id"], skip=(page - 1) * limit, limit=limit, mode=mode, role=role, search=search
    )
    all_sessions, _ = interview_service.list_completed_sessions_for_user(user["_id"])

    return {
        "interviews": [
            {
                "_id": str(session["_id"]),
                "jobRole": session.get("jobRole"),
                "mode": session.get("mode"),
                "createdAt": iso_date(session.get("createdAt")),
                "duration": session.get("duration", 0),
                "confidenceScore": session.get("confidenceScore", 0),
                "overallScore": session.get("overallScore", 0),
            }
            for session in interviews
        ],
        "total": total,
        "page": page,
        "totalPages": max((total + limit - 1) // limit, 1),
        "summary": {
            "totalSessions": len(all_sessions),
            "avgScore": average(all_sessions, "overallScore"),
            "tutorSessions": len([session for session in all_sessions if session.get("mode") == "tutor"]),
            "mockSessions": len([session for session in all_sessions if session.get("mode") == "mock"]),
        },
    }


# ---- insights ------------------------------------------------------------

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


def get_insights(user):
    sessions, _ = interview_service.list_completed_sessions_for_user(user["_id"], limit=10)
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

    return {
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


# ---- summary / report ------------------------------------------------
# Trivial pass-through: these reshape a single interview session's own
# fields (no cross-session aggregation), so the logic stays in
# interview.service where the session document shape is already known —
# feedback.router just exposes the URL and forwards the call.

def get_summary(user, session_id):
    return interview_service.get_summary(user, session_id)


def get_report(user, session_id):
    return interview_service.get_report(user, session_id)
