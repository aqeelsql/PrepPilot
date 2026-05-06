from flask import jsonify, request

from ..models.interview_model import InterviewSessionModel
from ..utils import average, change, iso_date


def get_stats():
    query = {"userId": request.user["_id"], "status": "completed"}
    sessions = list(InterviewSessionModel.collection().find(query).sort("createdAt", -1).limit(20))
    recent = sessions[:7]
    previous = sessions[7:14]
    total_interviews = InterviewSessionModel.collection().count_documents(query)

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

    return jsonify(
        {
            "user": {"name": request.user.get("fullName"), "email": request.user.get("email")},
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
    )
