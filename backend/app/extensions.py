import os

from flask_sock import Sock
from pymongo import MongoClient

mongo_client = None
db = None
sock = Sock()


def init_db(app):
    global mongo_client, db
    mongo_client = MongoClient(app.config["MONGO_URI"], serverSelectionTimeoutMS=int(os.getenv("MONGO_TIMEOUT_MS", "5000")))
    db_name = app.config["MONGO_URI"].rstrip("/").split("/")[-1].split("?")[0] or "prepPilot"
    db = mongo_client[db_name]


def get_db():
    if db is None:
        raise RuntimeError("Database has not been initialized.")
    return db
