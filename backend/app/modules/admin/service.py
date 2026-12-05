import csv
import io
import re
from datetime import timedelta

from ...config import settings
from ...database import get_db
from ...shared import scoring
from ...shared import scoring_constants as K
from ...shared.errors import BadRequestError, ConflictError, NotFoundError
from ...shared.utils import iso_date, now_utc, object_id, paginate
from ..interview import service as interview_service
from ..question_gen import adaptive
from . import repository

MAX_PAGE_SIZE = 100


def _page_limit(page, limit, default=20):
    page = max(int(page or 1), 1)
    limit = min(max(int(limit or default), 1), MAX_PAGE_SIZE)
    return page, limit


def _round(value, digits=0):
    if value is None:
        return None
    return round(value, digits) if digits else round(value)


def _safe_details(details):
    """Never let a caller log a password/token field, even by accident."""
    return {key: value for key, value in (details or {}).items() if key.lower() not in ("password", "token", "authorization")}


def _audit(admin, action, target_type, target_id, details, ip):
    repository.write_audit_log(
        {
            "adminId": str(admin["_id"]),
            "adminEmail": admin.get("email"),
            "action": action,
            "targetType": target_type,
            "targetId": str(target_id),
            "details": _safe_details(details),
            "ip": ip,
        }
    )


def _audit_view(entry):
    return {
        "id": str(entry["_id"]),
        "adminId": entry.get("adminId"),
        "adminEmail": entry.get("adminEmail"),
        "action": entry.get("action"),
        "targetType": entry.get("targetType"),
        "targetId": entry.get("targetId"),
        "details": entry.get("details") or {},
        "ip": entry.get("ip"),
        "createdAt": iso_date(entry.get("createdAt")),
    }


# ---- me ---------------------------------------------------------------------


def get_me(admin):
    return {"id": str(admin["_id"]), "fullName": admin.get("fullName"), "email": admin.get("email"), "role": admin.get("role") or "user"}


# ---- overview -----------------------------------------------------------------

HISTOGRAM_LABELS = [f"{i}-{i + 9}" for i in range(0, 100, 10)] + ["100"]


def histogram_buckets(raw_buckets):
    """Pure shaping, unit-testable with a fixture list of
    {"_id": <bucket lower bound or 100>, "count": n} rows (what
    repository.score_histogram()'s $bucket stage returns)."""
    out = {label: 0 for label in HISTOGRAM_LABELS}
    for row in raw_buckets:
        key = row.get("_id")
        label = "100" if key == 100 else f"{key}-{key + 9}"
        out[label] = out.get(label, 0) + row.get("count", 0)
    return out


def judge_outcome_rates(outcomes):
    """Pure shaping, unit-testable with a fixture list of
    {"maxAttempt": n, "anyFallback": 0|1} rows (what
    repository.question_judge_outcomes() returns, one row per question)."""
    total = len(outcomes)
    if not total:
        return {"totalQuestions": 0, "fallbackRate": None, "regenerationRate": None}
    fallback = sum(1 for row in outcomes if row.get("anyFallback"))
    regenerated = sum(1 for row in outcomes if (row.get("maxAttempt") or 1) > 1)
    return {
        "totalQuestions": total,
        "fallbackRate": round(fallback / total, 3),
        "regenerationRate": round(regenerated / total, 3),
    }


def get_overview():
    now = now_utc()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    since_7d = now - timedelta(days=7)
    since_30d = now - timedelta(days=30)

    scores = repository.score_averages()
    llm_totals = repository.llm_usage_totals()

    return {
        "totals": repository.counts_overview(),
        "newUsers": {
            "today": repository.count_since("users", "createdAt", today_start),
            "last7d": repository.count_since("users", "createdAt", since_7d),
            "last30d": repository.count_since("users", "createdAt", since_30d),
        },
        "newSessions": {
            "today": repository.count_since("interviewsessions", "createdAt", today_start),
            "last7d": repository.count_since("interviewsessions", "createdAt", since_7d),
            "last30d": repository.count_since("interviewsessions", "createdAt", since_30d),
        },
        "activeUsers7d": repository.distinct_active_users(since_7d),
        "averageScores": {
            "overall": _round(scores.get("overall")),
            "content": _round(scores.get("content")),
            "communication": _round(scores.get("communication")),
            "confidence": _round(scores.get("confidence")),
        },
        "sessionsPerDay": [{"date": row["_id"], "count": row["count"]} for row in repository.sessions_per_day(since_30d)],
        "scoreHistogram": histogram_buckets(repository.score_histogram()),
        "evaluatorStatus": {(row["_id"] or "unknown"): row["count"] for row in repository.evaluator_status_counts()},
        "questionJudge": judge_outcome_rates(repository.question_judge_outcomes()),
        "llmUsage": {
            "calls": llm_totals.get("calls", 0),
            "tokens": llm_totals.get("tokens", 0),
            "errors": llm_totals.get("errors", 0),
            "avgLatencyMs": _round(llm_totals.get("avgLatency")),
        },
        "llmUsageByDayAndPurpose": [
            {
                "date": row["_id"]["day"],
                "purpose": row["_id"]["purpose"],
                "model": row["_id"]["model"],
                "calls": row["calls"],
                "errors": row["errors"],
                "tokens": row["tokens"],
                "avgLatencyMs": _round(row["avgLatency"]),
            }
            for row in repository.llm_usage_by_day_and_purpose(since_30d)
        ],
    }


# ---- users --------------------------------------------------------------------


def _user_view(user):
    return {
        "id": str(user["_id"]),
        "fullName": user.get("fullName"),
        "email": user.get("email"),
        "role": user.get("role") or "user",
        "isActive": user.get("isActive", True),
        "targetJobRole": user.get("targetJobRole"),
        "createdAt": iso_date(user.get("createdAt")),
        "lastLogin": iso_date(user.get("lastLogin")),
    }


def list_users(page=1, limit=20, search="", role="", status="", sort="-createdAt"):
    page, limit = _page_limit(page, limit)
    query = {}
    search = (search or "").strip()
    if search:
        pattern = re.escape(search)
        query["$or"] = [{"email": {"$regex": pattern, "$options": "i"}}, {"fullName": {"$regex": pattern, "$options": "i"}}]
    if role in ("user", "admin"):
        query.update(repository.role_query(role))
    if status == "active":
        query["isActive"] = True
    elif status == "disabled":
        query["isActive"] = False

    sort = sort or "-createdAt"
    sort_dir = -1 if sort.startswith("-") else 1
    sort_field = sort.lstrip("-") or "createdAt"

    users, total = repository.find_users(query, sort_field, sort_dir, (page - 1) * limit, limit)
    return {"items": [_user_view(user) for user in users], **paginate(total, page, limit)}


def get_user_detail(user_id):
    user = repository.find_user_by_id(user_id)
    if not user:
        raise NotFoundError("User not found.")
    stats = repository.user_session_stats(user_id) or {}
    return {
        **_user_view(user),
        "sessionCount": repository.total_session_count(user_id),
        "lastActivity": iso_date(stats.get("lastActivity")),
        "averageScores": {
            "overall": _round(stats.get("overall")),
            "content": _round(stats.get("content")),
            "communication": _round(stats.get("communication")),
            "confidence": _round(stats.get("confidence")),
        },
    }


def _is_last_active_admin(target):
    return target.get("role") == "admin" and target.get("isActive", True) and repository.count_admins(active_only=True) <= 1


def patch_user(admin, target_id, body, ip):
    if str(admin["_id"]) == str(target_id) and (body.role is not None or body.isActive is False):
        raise ConflictError("Admins cannot change their own role or disable their own account.")

    target = repository.find_user_by_id(target_id)
    if not target:
        raise NotFoundError("User not found.")

    demoting = body.role is not None and body.role != "admin" and target.get("role") == "admin"
    disabling = body.isActive is False and target.get("isActive", True)
    if (demoting or disabling) and _is_last_active_admin(target):
        raise ConflictError("Cannot remove the last active admin.")

    updates = {}
    if body.role is not None:
        updates["role"] = body.role
    if body.isActive is not None:
        updates["isActive"] = body.isActive
    if not updates:
        raise BadRequestError("No changes supplied.")

    updated = repository.update_user(target_id, updates)
    _audit(admin, "user.update", "user", target_id, updates, ip)
    return _user_view(updated)


def delete_user(admin, target_id, hard, ip):
    if str(admin["_id"]) == str(target_id):
        raise ConflictError("Admins cannot delete their own account.")

    target = repository.find_user_by_id(target_id)
    if not target:
        raise NotFoundError("User not found.")
    if _is_last_active_admin(target):
        raise ConflictError("Cannot delete the last active admin.")

    if hard:
        oid = object_id(target_id)
        interview_service.delete_all_sessions_for_user(oid)
        repository.hard_delete_user(target_id)
        _audit(admin, "user.delete_hard", "user", target_id, {}, ip)
    else:
        repository.soft_delete_user(target_id)
        _audit(admin, "user.delete_soft", "user", target_id, {}, ip)
    return {"success": True}


# ---- sessions -----------------------------------------------------------------


def _session_view(session):
    return {
        "id": str(session["_id"]),
        "userId": str(session["userId"]) if session.get("userId") else None,
        "jobRole": session.get("jobRole"),
        "mode": session.get("mode"),
        "status": session.get("status"),
        "createdAt": iso_date(session.get("createdAt")),
        "duration": session.get("duration", 0),
        "overallScore": scoring.session_score(session, "overallScore"),
        "confidenceScore": scoring.session_score(session, "confidenceScore"),
        "communicationScore": scoring.session_score(session, "communicationScore"),
        "answerQuality": scoring.session_score(session, "answerQuality"),
    }


def list_sessions(page=1, limit=20, user_id="", mode="", date_from="", date_to="", min_score=None, max_score=None, evaluator_status=""):
    page, limit = _page_limit(page, limit)
    query = {}
    if user_id:
        oid = object_id(user_id)
        if not oid:
            raise BadRequestError("Invalid userId.")
        query["userId"] = oid
    if mode in ("tutor", "mock"):
        query["mode"] = mode
    if date_from or date_to:
        rng = {}
        if date_from:
            rng["$gte"] = date_from
        if date_to:
            rng["$lte"] = date_to
        query["createdAt"] = rng
    if min_score is not None or max_score is not None:
        rng = {}
        if min_score is not None:
            rng["$gte"] = min_score
        if max_score is not None:
            rng["$lte"] = max_score
        query["overallScore"] = rng
    if evaluator_status:
        session_ids = repository.session_ids_with_evaluator_status(evaluator_status)
        query["_id"] = {"$in": session_ids}

    sessions, total = repository.find_sessions(query, "createdAt", -1, (page - 1) * limit, limit)
    return {"items": [_session_view(session) for session in sessions], **paginate(total, page, limit)}


def get_session_detail(session_id):
    result = interview_service.get_session_for_admin(session_id)
    if not result:
        raise NotFoundError("Interview session not found.")
    session = result["session"]
    return {**_session_view(session), "questionBreakdown": result["questionBreakdown"]}


EXPORT_COLUMNS = (
    "id", "userId", "jobRole", "mode", "status", "createdAt", "duration",
    "overallScore", "answerQuality", "communicationScore", "confidenceScore",
    "fillerWordCount", "speechPace",
)


def export_sessions_csv(user_id="", mode="", date_from="", date_to=""):
    query = {}
    if user_id:
        oid = object_id(user_id)
        if oid:
            query["userId"] = oid
    if mode in ("tutor", "mock"):
        query["mode"] = mode
    if date_from or date_to:
        rng = {}
        if date_from:
            rng["$gte"] = date_from
        if date_to:
            rng["$lte"] = date_to
        query["createdAt"] = rng

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(EXPORT_COLUMNS)
    for session in repository.find_sessions_for_export(query):
        view = _session_view(session)
        writer.writerow(
            [
                view["id"], view["userId"], view["jobRole"], view["mode"], view["status"], view["createdAt"],
                session.get("duration", 0), view["overallScore"], view["answerQuality"], view["communicationScore"],
                view["confidenceScore"], session.get("fillerWordCount", 0), session.get("speechPace"),
            ]
        )
    return buffer.getvalue()


# ---- questions ----------------------------------------------------------------


def _question_view(question):
    return {
        "id": str(question["_id"]),
        "sessionId": str(question["sessionId"]) if question.get("sessionId") else None,
        "order": question.get("order"),
        "questionText": question.get("questionText"),
        "askedAt": iso_date(question.get("askedAt")),
        "disabled": bool(question.get("disabled", False)),
        "flagged": bool(question.get("flagged", False)),
        "createdAt": iso_date(question.get("createdAt")),
        # Adaptive difficulty (read-only; see question_gen/adaptive.py). Null
        # on a question stored before this feature existed.
        "adaptiveBand": question.get("adaptiveBand"),
        "adaptiveTrace": question.get("adaptiveTrace"),
        "difficultyCheck": question.get("difficultyCheck"),
        "adaptiveNote": adaptive.wording(question.get("adaptiveTrace"), question.get("difficultyCheck")),
    }


def list_questions(page=1, limit=20, search=""):
    page, limit = _page_limit(page, limit)
    query = {}
    search = (search or "").strip()
    if search:
        query["questionText"] = {"$regex": re.escape(search), "$options": "i"}
    items, total = repository.find_questions(query, (page - 1) * limit, limit)
    return {"items": [_question_view(question) for question in items], **paginate(total, page, limit)}


def _judgement_view(judgement):
    return {
        "attempt": judgement.get("attempt"),
        "question": judgement.get("question"),
        "passed": judgement.get("passed"),
        "usedFallback": judgement.get("used_fallback"),
        "judgeExhausted": judgement.get("judge_exhausted"),
        "reason": judgement.get("reason"),
        "evidence": judgement.get("evidence"),
        "model": judgement.get("model"),
        "error": judgement.get("error"),
        "createdAt": iso_date(judgement.get("created_at")),
    }


def get_question_detail(question_id):
    question = repository.find_question_by_id(question_id)
    if not question:
        raise NotFoundError("Question not found.")
    judgements = repository.find_judgements_for_question(question.get("sessionId"), question.get("order"))
    return {**_question_view(question), "judgements": [_judgement_view(j) for j in judgements]}


def patch_question(admin, question_id, body, ip):
    question = repository.find_question_by_id(question_id)
    if not question:
        raise NotFoundError("Question not found.")
    updates = {}
    if body.disabled is not None:
        updates["disabled"] = body.disabled
    if body.flagged is not None:
        updates["flagged"] = body.flagged
    if not updates:
        raise BadRequestError("No changes supplied.")
    updated = repository.update_question(question_id, updates)
    _audit(admin, "question.update", "question", question_id, updates, ip)
    return _question_view(updated)


# ---- AI usage -----------------------------------------------------------------


def get_ai_usage(days=30):
    since = now_utc() - timedelta(days=max(int(days or 30), 1))
    totals = repository.llm_usage_totals(since)
    by_day = repository.llm_usage_by_day_and_purpose(since)
    return {
        "totals": {
            "calls": totals.get("calls", 0),
            "tokens": totals.get("tokens", 0),
            "errors": totals.get("errors", 0),
            "avgLatencyMs": _round(totals.get("avgLatency")),
        },
        "byDay": [
            {
                "date": row["_id"]["day"],
                "purpose": row["_id"]["purpose"],
                "model": row["_id"]["model"],
                "calls": row["calls"],
                "errors": row["errors"],
                "tokens": row["tokens"],
                "avgLatencyMs": _round(row["avgLatency"]),
            }
            for row in by_day
        ],
    }


def get_ai_usage_failures(limit=50):
    limit = min(max(int(limit or 50), 1), MAX_PAGE_SIZE)
    rows = repository.llm_recent_failures(limit)
    return [
        {
            "id": str(row["_id"]),
            "purpose": row.get("purpose"),
            "model": row.get("model"),
            "error": row.get("error"),
            "sessionId": row.get("sessionId"),
            "answerId": row.get("answerId"),
            "createdAt": iso_date(row.get("createdAt")),
        }
        for row in rows
    ]


# ---- scoring config (read-only) -----------------------------------------------


def get_scoring_config():
    return {
        "scoringVersion": scoring.SCORING_VERSION,
        "contentWeights": dict(K.CONTENT_WEIGHTS),
        "communicationWeights": dict(K.COMMUNICATION_WEIGHTS),
        "confidenceWeights": dict(K.CONFIDENCE_WEIGHTS),
        "overallWeights": dict(K.OVERALL_WEIGHTS),
        "minCoverage": K.MIN_COVERAGE,
        "weakComponentThreshold": K.WEAK_COMPONENT_THRESHOLD,
        "criticalComponentThreshold": K.CRITICAL_COMPONENT_THRESHOLD,
        "paceRange": {"low": K.PACE_WPM_LOW, "high": K.PACE_WPM_HIGH},
        "offTopicContentCap": K.OFF_TOPIC_CONTENT_CAP,
        "gatedOverallValue": K.GATED_OVERALL_VALUE,
    }


# ---- system status ------------------------------------------------------------


def get_system_status():
    db_status = "ok"
    try:
        get_db().command("ping")
    except Exception as error:
        db_status = f"down: {type(error).__name__}"
    return {
        "database": {"status": db_status},
        "llm": {
            "configured": bool(settings.GROQ_API_KEY),
            "model": settings.GROQ_MODEL or None,
            "fallbackModel": settings.GROQ_MODEL_FALLBACK or None,
        },
        "speechToText": {"configured": bool(settings.DEEPGRAM_API_KEY)},
        "textToSpeech": {"configured": bool(settings.DEEPGRAM_API_KEY)},
    }


# ---- audit log ----------------------------------------------------------------


def list_audit_logs(page=1, limit=20, admin_id="", action=""):
    page, limit = _page_limit(page, limit)
    query = {}
    if admin_id:
        query["adminId"] = admin_id
    if action:
        query["action"] = action
    items, total = repository.find_audit_logs(query, (page - 1) * limit, limit)
    return {"items": [_audit_view(item) for item in items], **paginate(total, page, limit)}
