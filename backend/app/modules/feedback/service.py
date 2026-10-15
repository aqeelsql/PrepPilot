from ...shared import scoring
from ...shared import scoring_constants as K
from ...shared.utils import average, change, iso_date, now_utc
from ..interview import service as interview_service


# ---- dashboard -------------------------------------------------------

def _real_scores(sessions):
    """Sessions with pre-scoring (random) score fields replaced by None, so
    averages, trends and columns only ever see real or null values. Their
    weakAreas were fixed template text, so those are dropped too."""
    return [
        {
            **session,
            **{name: scoring.session_score(session, name) for name in scoring.SCORED_SESSION_FIELDS},
            "weakAreas": session.get("weakAreas") if session.get("scoringVersion") else [],
        }
        for session in sessions
    ]


def get_dashboard_stats(user):
    sessions, total_interviews = interview_service.list_completed_sessions_for_user(user["_id"], limit=20)
    sessions = _real_scores(sessions)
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
            "score": session.get("confidenceScore"),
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
            "overallScore": session.get("overallScore"),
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
    interviews = _real_scores(interviews)
    all_sessions, _ = interview_service.list_completed_sessions_for_user(user["_id"])
    all_sessions = _real_scores(all_sessions)

    return {
        "interviews": [
            {
                "_id": str(session["_id"]),
                "jobRole": session.get("jobRole"),
                "mode": session.get("mode"),
                "createdAt": iso_date(session.get("createdAt")),
                "duration": session.get("duration", 0),
                "confidenceScore": session.get("confidenceScore"),
                "overallScore": session.get("overallScore"),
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


def _look_away_per_answer(session):
    events = session.get("visionEvents") or {}
    answers = events.get("answers_with_camera")
    if not answers:
        return None
    return (events.get("gaze_away") or {}).get("count", 0) / answers


def _look_away_status(value):
    if value is None:
        return None
    if value <= K.LOOK_AWAY_PER_ANSWER_GOOD_MAX:
        return "good"
    if value <= K.LOOK_AWAY_PER_ANSWER_IMPROVING_MAX:
        return "improving"
    return "critical"


def _variation_status(value):
    if value is None:
        return None
    if value <= K.CONFIDENCE_VARIATION_GOOD_MAX:
        return "good"
    if value <= K.CONFIDENCE_VARIATION_IMPROVING_MAX:
        return "improving"
    return "critical"


def get_insights(user):
    sessions, _ = interview_service.list_completed_sessions_for_user(user["_id"], limit=10)
    sessions = _real_scores(sessions)
    ordered = list(reversed(sessions))
    # Only camera-tracked sessions have a real eye-contact measurement; old
    # sessions stored random numbers with visionTracked = false, new ones
    # store null. Neither counts toward the average.
    eye_contact_series = [
        session.get("eyeContactScore") if session.get("visionTracked") and isinstance(session.get("eyeContactScore"), (int, float)) else None
        for session in ordered
    ]
    tracked_eye_contact = [value for value in eye_contact_series if value is not None]
    avg_eye_contact = _avg(tracked_eye_contact) if tracked_eye_contact else None
    avg_filler_words = _avg([session.get("fillerWordCount", 0) for session in ordered])
    # Per session: std of that session's per-answer Confidence, in points
    # (shared/scoring.py summarize_session). Null for sessions with < 2
    # scored answers and for old sessions, whose confidence was random.
    variation_series = [session.get("confidenceVariation") for session in ordered]
    tracked_variation = [value for value in variation_series if isinstance(value, (int, float))]
    avg_variation = round(sum(tracked_variation) / len(tracked_variation), 1) if tracked_variation else None

    # Looked-away episodes per camera-tracked answer, per session (from the
    # per-answer camera summaries); null for sessions without camera data.
    look_away_series = [_look_away_per_answer(session) for session in ordered]
    tracked_look_away = [value for value in look_away_series if value is not None]
    avg_look_away = round(sum(tracked_look_away) / len(tracked_look_away), 1) if tracked_look_away else None

    weak_areas = []
    for session in sessions:
        for area in session.get("weakAreas") or []:
            weak_areas.append(
                {
                    "title": area.get("area", "Interview skill"),
                    "description": area.get("description", ""),
                    "recommendation": scoring.recommendation_for_area(area.get("area", "")),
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
                "status": _status_from_value(avg_eye_contact) if avg_eye_contact is not None else None,
                "value": f"{avg_eye_contact}%" if avg_eye_contact is not None else None,
                "trend": (tracked_eye_contact[-1] - tracked_eye_contact[0]) if len(tracked_eye_contact) >= 2 else None,
                "description": "Average eye contact score from recent camera-tracked sessions.",
            },
            {
                "area": "Filler Words",
                "status": _status_from_value(avg_filler_words, False),
                "value": avg_filler_words,
                "trend": (ordered[-1].get("fillerWordCount", 0) - ordered[0].get("fillerWordCount", 0)) if len(ordered) >= 2 else 0,
                "description": "Average filler words per interview.",
            },
            {
                "area": "Looking Away",
                "status": _look_away_status(avg_look_away),
                "value": f"{avg_look_away} per answer" if avg_look_away is not None else None,
                "trend": round(tracked_look_away[-1] - tracked_look_away[0], 1) if len(tracked_look_away) >= 2 else None,
                "description": "How often you looked away from the camera for 1 s or more, per answer.",
            },
            {
                "area": "Confidence Variation",
                "status": _variation_status(avg_variation),
                "value": f"{avg_variation} pts" if avg_variation is not None else None,
                "trend": (tracked_variation[-1] - tracked_variation[0]) if len(tracked_variation) >= 2 else None,
                "description": "How much your confidence score varies between answers within an interview (standard deviation, points).",
            },
        ],
        "trends": {
            "eyeContact": [{"session": index + 1, "value": value} for index, value in enumerate(eye_contact_series)],
            "fillerWords": [{"session": index + 1, "count": session.get("fillerWordCount", 0)} for index, session in enumerate(ordered)],
            "lookAway": [{"session": index + 1, "value": value} for index, value in enumerate(look_away_series)],
            # Legacy names: `confidenceVolatility` / `variance` now hold the
            # std of per-answer Confidence within each session, in points.
            "confidenceVolatility": [{"session": index + 1, "variance": value} for index, value in enumerate(variation_series)],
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
