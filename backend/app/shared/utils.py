from datetime import datetime, timezone
from math import ceil

from bson import ObjectId


def now_utc():
    return datetime.now(timezone.utc)


def object_id(value):
    try:
        return ObjectId(value)
    except Exception:
        return None


def iso_date(value):
    if not value:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def serialize_doc(doc):
    if not doc:
        return None
    output = {}
    for key, value in doc.items():
        if key == "_id":
            output["_id"] = str(value)
        elif isinstance(value, ObjectId):
            output[key] = str(value)
        elif isinstance(value, datetime):
            output[key] = iso_date(value)
        elif isinstance(value, list):
            output[key] = [serialize_doc(item) if isinstance(item, dict) else str(item) if isinstance(item, ObjectId) else item for item in value]
        elif isinstance(value, dict):
            output[key] = serialize_doc(value)
        else:
            output[key] = value
    return output


def user_payload(user):
    first_name = user.get("firstName") or (user.get("fullName", "").split(" ")[0] if user.get("fullName") else "")
    last_name = user.get("lastName") or " ".join(user.get("fullName", "").split(" ")[1:])
    return {
        "_id": str(user["_id"]),
        "id": str(user["_id"]),
        "name": user.get("fullName") or f"{first_name} {last_name}".strip(),
        "fullName": user.get("fullName") or f"{first_name} {last_name}".strip(),
        "firstName": first_name,
        "lastName": last_name,
        "email": user.get("email"),
        "targetJobRole": user.get("targetJobRole"),
        "linkedIn": user.get("linkedIn"),
        "avatarUrl": user.get("avatarUrl") or user.get("profilePicture"),
        "aiCredits": user.get("aiCredits", 50),
    }


def paginate(total, page, limit):
    total_pages = max(1, ceil(total / limit)) if total else 1
    return {"total": total, "page": page, "totalPages": total_pages}


def average(items, key):
    """Mean of the non-null values; None when there are none (never 0 —
    a missing score must not read as a real zero)."""
    values = [item[key] for item in items if isinstance(item.get(key), (int, float)) and not isinstance(item.get(key), bool)]
    return round(sum(values) / len(values)) if values else None


def change(current, previous):
    if current is None or previous is None:
        return None
    return round(current - previous)
