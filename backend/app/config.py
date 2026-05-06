import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

# Load from the .env file that lives next to this package (backend/.env),
# regardless of the working directory Flask is launched from.
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)


class Config:
    ENV_NAME = os.getenv("FLASK_ENV") or os.getenv("NODE_ENV") or "development"
    SECRET_KEY = os.getenv("JWT_SECRET", "prepPilot_super_secret_jwt_key_2024")
    JWT_SECRET = SECRET_KEY
    JWT_EXPIRES_IN = os.getenv("JWT_EXPIRES_IN", "7d")
    MONGO_URI = os.getenv("MONGO_URI") or os.getenv("MONGODB_URI") or "mongodb://localhost:27017/prepPilot"
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024
    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY", "")

    @staticmethod
    def jwt_delta():
        raw = Config.JWT_EXPIRES_IN
        if raw.endswith("d"):
            return timedelta(days=int(raw[:-1] or 7))
        if raw.endswith("h"):
            return timedelta(hours=int(raw[:-1] or 1))
        return timedelta(seconds=int(raw or 604800))

    @staticmethod
    def allowed_origins():
        configured = [origin.strip() for origin in os.getenv("CLIENT_URL", "").split(",") if origin.strip()]
        return list(
            {
                "http://localhost:3000",
                "http://127.0.0.1:3000",
                "http://localhost:5173",
                "http://127.0.0.1:5173",
                *configured,
            }
        )
