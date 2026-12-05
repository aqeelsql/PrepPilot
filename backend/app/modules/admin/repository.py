"""
Raw Mongo access for the admin module — thin query/aggregation functions
only, no shaping or business rules (that's admin/service.py, where it's
testable without a database by feeding fixture lists to the pure functions
that consume these results). Every user-facing read excludes the password
hash at the query level (USER_PROJECTION), not by trusting a response model
to strip it later.
"""

from ...database import get_db
from ...shared.utils import now_utc, object_id

USER_PROJECTION = {"password": 0}


def db():
    return get_db()


# ---- audit log -------------------------------------------------------------


def write_audit_log(entry: dict) -> None:
    db().admin_audit_logs.insert_one({**entry, "createdAt": now_utc()})


def find_audit_logs(query: dict, skip: int, limit: int):
    cursor = db().admin_audit_logs.find(query).sort("createdAt", -1).skip(skip).limit(limit)
    return list(cursor), db().admin_audit_logs.count_documents(query)


# ---- users ------------------------------------------------------------------


def role_query(role: str) -> dict:
    """A document with no `role` field is an old pre-admin-module user and
    counts as role "user" — never requires a migration to be found/filtered."""
    if role == "user":
        return {"$or": [{"role": "user"}, {"role": {"$exists": False}}, {"role": None}]}
    return {"role": role}


def find_users(query: dict, sort_field: str, sort_dir: int, skip: int, limit: int):
    cursor = db().users.find(query, USER_PROJECTION).sort(sort_field, sort_dir).skip(skip).limit(limit)
    return list(cursor), db().users.count_documents(query)


def find_user_by_id(user_id):
    oid = object_id(user_id)
    return db().users.find_one({"_id": oid}, USER_PROJECTION) if oid else None


def find_user_by_id_raw(user_id):
    """Internal use only (self/last-admin checks) — still excludes the password hash."""
    return find_user_by_id(user_id)


def count_admins(active_only=True) -> int:
    query = {"role": "admin"}
    if active_only:
        query["isActive"] = True
    return db().users.count_documents(query)


def update_user(user_id, updates: dict):
    oid = object_id(user_id)
    db().users.update_one({"_id": oid}, {"$set": {**updates, "updatedAt": now_utc()}})
    return find_user_by_id(oid)


def soft_delete_user(user_id):
    return update_user(user_id, {"isActive": False, "deletedAt": now_utc()})


def hard_delete_user(user_id) -> None:
    oid = object_id(user_id)
    db().users.delete_one({"_id": oid})


def user_session_stats(user_id) -> dict | None:
    oid = object_id(user_id)
    pipeline = [
        {"$match": {"userId": oid, "scoringVersion": {"$exists": True}}},
        {
            "$group": {
                "_id": None,
                "overall": {"$avg": "$overallScore"},
                "content": {"$avg": "$answerQuality"},
                "communication": {"$avg": "$communicationScore"},
                "confidence": {"$avg": "$confidenceScore"},
                "lastActivity": {"$max": "$updatedAt"},
            }
        },
    ]
    result = list(db().interviewsessions.aggregate(pipeline))
    return result[0] if result else None


def total_session_count(user_id) -> int:
    oid = object_id(user_id)
    return db().interviewsessions.count_documents({"userId": oid})


# ---- sessions ---------------------------------------------------------------


def find_sessions(query: dict, sort_field: str, sort_dir: int, skip: int, limit: int):
    cursor = db().interviewsessions.find(query).sort(sort_field, sort_dir).skip(skip).limit(limit)
    return list(cursor), db().interviewsessions.count_documents(query)


def find_sessions_for_export(query: dict):
    return list(db().interviewsessions.find(query))


def session_ids_with_evaluator_status(status: str) -> list:
    """Session ids that have at least one answer with this evaluation
    status — used to intersect with the sessions list filter. Small enough
    collections that a $lookup-free two-step query is simpler than an
    aggregation pipeline here."""
    cursor = db().answers.find({"evaluation.status": status}, {"sessionId": 1})
    return list({row["sessionId"] for row in cursor})


# ---- questions --------------------------------------------------------------


def find_questions(query: dict, skip: int, limit: int):
    cursor = db().questions.find(query).sort("createdAt", -1).skip(skip).limit(limit)
    return list(cursor), db().questions.count_documents(query)


def find_question_by_id(question_id):
    oid = object_id(question_id)
    return db().questions.find_one({"_id": oid}) if oid else None


def update_question(question_id, updates: dict):
    oid = object_id(question_id)
    db().questions.update_one({"_id": oid}, {"$set": {**updates, "updatedAt": now_utc()}})
    return find_question_by_id(oid)


def find_judgements_for_question(session_id, question_order) -> list:
    """question_judgements rows store session_id as a plain string and
    question_index as the 1-based position the question had when it was
    generated (see question_gen/judge.py) — the same value as the
    question's own `order` field."""
    if question_order is None:
        return []
    return list(
        db()
        .question_judgements.find({"session_id": str(session_id), "question_index": question_order})
        .sort("created_at", 1)
    )


# ---- overview / AI usage aggregations ---------------------------------------


def counts_overview() -> dict:
    return {
        "users": db().users.count_documents({}),
        "sessions": db().interviewsessions.count_documents({}),
        "questions": db().questions.count_documents({}),
        "answers": db().answers.count_documents({}),
    }


def count_since(collection_name: str, field: str, since) -> int:
    return db()[collection_name].count_documents({field: {"$gte": since}})


def distinct_active_users(since) -> int:
    return len(db().interviewsessions.distinct("userId", {"updatedAt": {"$gte": since}}))


def score_averages() -> dict:
    pipeline = [
        {"$match": {"scoringVersion": {"$exists": True}}},
        {
            "$group": {
                "_id": None,
                "overall": {"$avg": "$overallScore"},
                "content": {"$avg": "$answerQuality"},
                "communication": {"$avg": "$communicationScore"},
                "confidence": {"$avg": "$confidenceScore"},
            }
        },
    ]
    result = list(db().interviewsessions.aggregate(pipeline))
    return result[0] if result else {}


def sessions_per_day(since) -> list:
    pipeline = [
        {"$match": {"createdAt": {"$gte": since}}},
        {"$group": {"_id": {"$dateToString": {"format": "%Y-%m-%d", "date": "$createdAt"}}, "count": {"$sum": 1}}},
        {"$sort": {"_id": 1}},
    ]
    return list(db().interviewsessions.aggregate(pipeline))


def score_histogram() -> list:
    pipeline = [
        {"$match": {"scoringVersion": {"$exists": True}, "overallScore": {"$ne": None}}},
        {
            "$bucket": {
                "groupBy": "$overallScore",
                "boundaries": list(range(0, 101, 10)),
                "default": 100,
                "output": {"count": {"$sum": 1}},
            }
        },
    ]
    return list(db().interviewsessions.aggregate(pipeline))


def evaluator_status_counts() -> list:
    return list(db().answers.aggregate([{"$group": {"_id": "$evaluation.status", "count": {"$sum": 1}}}]))


def question_judge_outcomes() -> list:
    """One row per (session, question) with the worst-case attempt count and
    whether a fallback question was ever used for it, over all logged judge
    attempts — fed to admin/service.py's pure rate calculation."""
    pipeline = [
        {
            "$group": {
                "_id": {"session_id": "$session_id", "question_index": "$question_index"},
                "maxAttempt": {"$max": "$attempt"},
                "anyFallback": {"$max": {"$cond": [{"$eq": ["$used_fallback", True]}, 1, 0]}},
            }
        }
    ]
    return list(db().question_judgements.aggregate(pipeline))


def llm_usage_totals(since=None) -> dict:
    match = {"createdAt": {"$gte": since}} if since else {}
    pipeline = [
        {"$match": match},
        {
            "$group": {
                "_id": None,
                "calls": {"$sum": 1},
                "tokens": {"$sum": {"$ifNull": ["$totalTokens", 0]}},
                "errors": {"$sum": {"$cond": [{"$eq": ["$success", False]}, 1, 0]}},
                "avgLatency": {"$avg": "$latencyMs"},
            }
        },
    ]
    result = list(db().llm_usage_logs.aggregate(pipeline))
    return result[0] if result else {}


def llm_usage_by_day_and_purpose(since) -> list:
    pipeline = [
        {"$match": {"createdAt": {"$gte": since}}},
        {
            "$group": {
                "_id": {
                    "day": {"$dateToString": {"format": "%Y-%m-%d", "date": "$createdAt"}},
                    "purpose": "$purpose",
                    "model": "$model",
                },
                "calls": {"$sum": 1},
                "errors": {"$sum": {"$cond": [{"$eq": ["$success", False]}, 1, 0]}},
                "tokens": {"$sum": {"$ifNull": ["$totalTokens", 0]}},
                "avgLatency": {"$avg": "$latencyMs"},
            }
        },
        {"$sort": {"_id.day": 1}},
    ]
    return list(db().llm_usage_logs.aggregate(pipeline))


def llm_recent_failures(limit=50) -> list:
    cursor = db().llm_usage_logs.find({"success": False}).sort("createdAt", -1).limit(limit)
    return list(cursor)
