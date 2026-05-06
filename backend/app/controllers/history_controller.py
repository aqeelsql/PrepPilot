import re

from flask import jsonify, request

from ..models.interview_model import InterviewSessionModel
from ..utils import average, iso_date


def list_interviews():
    page = max(int(request.args.get("page", 1) or 1), 1)
    limit = min(max(int(request.args.get("limit", 10) or 10), 1), 50)
    role = (request.args.get("role") or "").strip()
    mode = (request.args.get("mode") or "").strip()
    search = (request.args.get("search") or "").strip()

    query = {"userId": request.user["_id"], "status": "completed"}
    if mode in ["tutor", "mock"]:
        query["mode"] = mode
    if role:
        query["jobRole"] = role
    if search:
        query["jobRole"] = {"$regex": re.escape(search), "$options": "i"}

    collection = InterviewSessionModel.collection()
    total = collection.count_documents(query)
    interviews = list(collection.find(query).sort("createdAt", -1).skip((page - 1) * limit).limit(limit))
    all_sessions = list(collection.find({"userId": request.user["_id"], "status": "completed"}))

    return jsonify(
        {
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
    )
