import os

from pymongo import MongoClient
from pymongo.database import Database

from .config import settings

_client: MongoClient | None = None
_db: Database | None = None


def init_db() -> None:
    """Create the single shared Mongo connection. Called once at app startup."""
    global _client, _db
    _client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=int(os.getenv("MONGO_TIMEOUT_MS", "5000")))
    db_name = settings.MONGO_URI.rstrip("/").split("/")[-1].split("?")[0] or "prepPilot"
    _db = _client[db_name]
    _ensure_indexes(_db)


def _ensure_indexes(db: Database) -> None:
    """Idempotent — create_index is a no-op when the index already exists.
    Wrapped so a permissions issue or a pre-existing duplicate-email dataset
    never blocks startup; it only means that one index didn't get created."""
    try:
        db.users.create_index("email", unique=True)
        db.users.create_index("role")
        db.interviewsessions.create_index([("userId", 1), ("createdAt", -1)])
        db.admin_audit_logs.create_index([("createdAt", -1)])
    except Exception as error:
        print(f"[Database] Index creation skipped: {type(error).__name__}: {error}")


def get_db() -> Database:
    if _db is None:
        raise RuntimeError("Database has not been initialized.")
    return _db
