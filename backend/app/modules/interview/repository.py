from bson import ObjectId

from ...database import get_db
from ...shared.utils import now_utc, object_id


class InterviewSessionRepository:
    @staticmethod
    def collection():
        return get_db().interviewsessions

    @classmethod
    def create(cls, data):
        timestamp = now_utc()
        payload = {
            "mode": "tutor",
            "status": "setup",
            "duration": 0,
            # Null until real answers are scored (shared/scoring.py) — never
            # a placeholder number.
            "overallScore": None,
            "confidenceScore": None,
            "communicationScore": None,
            "answerQuality": None,
            "speechPace": None,
            "fillerWordCount": 0,
            "eyeContactScore": None,
            "postureScore": None,
            "nervousnessScore": None,
            "nervousnessSubscores": None,
            "visionTracked": False,
            "weakAreas": [],
            "questions": [],
            "answers": [],
            "emotionDistribution": {"neutral": 40, "confident": 35, "nervous": 20, "stressed": 5},
            "resumeSummary": "",
            "resumeTextCharacters": 0,
            "contextUsed": "job role only",
            **data,
            "createdAt": data.get("createdAt", timestamp),
            "updatedAt": timestamp,
        }
        result = cls.collection().insert_one(payload)
        return cls.find_by_id(result.inserted_id)

    @classmethod
    def find_by_id(cls, session_id):
        oid = object_id(session_id) if isinstance(session_id, str) else session_id
        return cls.collection().find_one({"_id": oid}) if oid else None

    @classmethod
    def find_owned(cls, session_id, user_id):
        sid = object_id(session_id) if isinstance(session_id, str) else session_id
        uid = object_id(user_id) if isinstance(user_id, str) else user_id
        return cls.collection().find_one({"_id": sid, "userId": uid}) if sid and uid else None

    @classmethod
    def update(cls, session_id, updates):
        updates["updatedAt"] = now_utc()
        cls.collection().update_one({"_id": object_id(session_id) if isinstance(session_id, str) else session_id}, {"$set": updates})
        return cls.find_by_id(session_id)

    @classmethod
    def find_many(cls, query, sort_field="createdAt", sort_dir=-1, skip=0, limit=None):
        cursor = cls.collection().find(query).sort(sort_field, sort_dir).skip(skip)
        if limit is not None:
            cursor = cursor.limit(limit)
        return list(cursor)

    @classmethod
    def count(cls, query):
        return cls.collection().count_documents(query)

    @classmethod
    def delete_many_for_user(cls, user_id):
        uid = object_id(user_id) if isinstance(user_id, str) else user_id
        return cls.collection().delete_many({"userId": uid})


class QuestionRepository:
    @staticmethod
    def collection():
        return get_db().questions

    @classmethod
    def create_many(cls, session_id, questions):
        now = now_utc()
        sid = object_id(session_id) if isinstance(session_id, str) else session_id
        start_order = cls.collection().count_documents({"sessionId": sid}) + 1
        docs = [
            {
                "sessionId": sid,
                "order": start_order + index,
                "questionText": text,
                "createdAt": now,
                "updatedAt": now,
            }
            for index, text in enumerate(questions)
        ]
        if not docs:
            return []
        result = cls.collection().insert_many(docs)
        return list(cls.collection().find({"_id": {"$in": result.inserted_ids}}).sort("order", 1))

    @classmethod
    def find_for_session(cls, session_id):
        sid = object_id(session_id) if isinstance(session_id, str) else session_id
        return list(cls.collection().find({"sessionId": sid}).sort("order", 1))

    @classmethod
    def find_by_id(cls, question_id):
        return cls.collection().find_one({"_id": question_id})

    @classmethod
    def update_by_id(cls, question_id, updates):
        updates["updatedAt"] = now_utc()
        cls.collection().update_one({"_id": question_id}, {"$set": updates})

    @classmethod
    def delete_for_sessions(cls, session_ids):
        return cls.collection().delete_many({"sessionId": {"$in": session_ids}})


class AnswerRepository:
    @staticmethod
    def collection():
        return get_db().answers

    @classmethod
    def create(cls, data):
        now = now_utc()
        payload = {**data, "createdAt": now, "updatedAt": now}
        result = cls.collection().insert_one(payload)
        return cls.collection().find_one({"_id": result.inserted_id})

    @classmethod
    def find_by_id(cls, answer_id):
        aid = object_id(answer_id) if isinstance(answer_id, str) else answer_id
        return cls.collection().find_one({"_id": aid}) if aid else None

    @classmethod
    def update_by_id(cls, answer_id, updates):
        cls.collection().update_one({"_id": answer_id}, {"$set": {**updates, "updatedAt": now_utc()}})

    @classmethod
    def find_for_session(cls, session_id):
        sid = object_id(session_id) if isinstance(session_id, str) else session_id
        return list(cls.collection().find({"sessionId": sid}))

    @classmethod
    def count_for_session(cls, session_id):
        sid = object_id(session_id) if isinstance(session_id, str) else session_id
        return cls.collection().count_documents({"sessionId": sid})

    @classmethod
    def delete_for_sessions(cls, session_ids):
        ids = [sid if isinstance(sid, ObjectId) else object_id(sid) for sid in session_ids]
        return cls.collection().delete_many({"sessionId": {"$in": ids}})
