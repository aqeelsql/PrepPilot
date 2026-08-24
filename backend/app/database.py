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


def get_db() -> Database:
    if _db is None:
        raise RuntimeError("Database has not been initialized.")
    return _db
