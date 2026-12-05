from ...database import get_db
from ...shared.utils import now_utc, object_id


class UserRepository:
    @staticmethod
    def collection():
        return get_db().users

    @classmethod
    def find_by_id(cls, user_id):
        if not user_id:
            return None
        user_id = object_id(user_id) if isinstance(user_id, str) else user_id
        return cls.collection().find_one({"_id": user_id})

    @classmethod
    def find_by_email(cls, email):
        return cls.collection().find_one({"email": (email or "").lower().strip()})

    @classmethod
    def find_by_verification_token(cls, token):
        if not token:
            return None
        return cls.collection().find_one({"emailVerificationToken": token})

    @classmethod
    def create(cls, data):
        timestamp = now_utc()
        payload = {
            **data,
            "email": data["email"].lower().strip(),
            "isActive": True,
            # Missing on every pre-admin-module document too — read sites
            # must treat a missing role as "user" rather than requiring a
            # migration (see admin/repository.py's role_query).
            "role": data.get("role", "user"),
            "aiCredits": data.get("aiCredits", 50),
            "profilePicture": data.get("profilePicture"),
            "avatarUrl": data.get("avatarUrl"),
            "resume": data.get(
                "resume",
                {
                    "fileName": None,
                    "fileSize": None,
                    "uploadedAt": None,
                    "isActive": False,
                    "url": None,
                    "summary": "",
                    "charactersExtracted": 0,
                },
            ),
            "createdAt": timestamp,
            "updatedAt": timestamp,
        }
        result = cls.collection().insert_one(payload)
        return cls.find_by_id(result.inserted_id)

    @classmethod
    def update_by_id(cls, user_id, updates):
        updates["updatedAt"] = now_utc()
        cls.collection().update_one({"_id": object_id(user_id) if isinstance(user_id, str) else user_id}, {"$set": updates})
        return cls.find_by_id(object_id(user_id) if isinstance(user_id, str) else user_id)

    @classmethod
    def delete_by_id(cls, user_id):
        return cls.collection().delete_one({"_id": object_id(user_id) if isinstance(user_id, str) else user_id})
