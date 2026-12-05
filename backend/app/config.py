import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

# Load from the .env file that lives next to the backend package (backend/.env),
# regardless of the working directory the app is launched from.
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)


class Settings:
    ENV_NAME = os.getenv("FLASK_ENV") or os.getenv("NODE_ENV") or "development"
    JWT_SECRET = os.getenv("JWT_SECRET", "prepPilot_super_secret_jwt_key_2024")
    JWT_EXPIRES_IN = os.getenv("JWT_EXPIRES_IN", "7d")
    MONGO_URI = os.getenv("MONGO_URI") or os.getenv("MONGODB_URI") or "mongodb://localhost:27017/prepPilot"
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024
    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
    # Model names are config, not code — set them in .env (see .env.example),
    # never as a string literal here. An empty GROQ_MODEL means every Groq
    # call fails fast with a clear API error, surfaced through the existing
    # retry/fallback handling in question_gen — not a silent wrong model.
    #
    # Reasoning models (e.g. the gpt-oss family) burn part of their token
    # budget on hidden "reasoning" tokens before the actual answer, so
    # callers need generous max_tokens or short prompts get silently
    # truncated (finish_reason "length" with empty content). See
    # question_gen/service.py's call sites.
    GROQ_MODEL = os.getenv("GROQ_MODEL", "")
    # Tried only for interview-question generation, and only after GROQ_MODEL
    # has used up its retries (e.g. that model is rate-limited or down) — one
    # more model before giving up and using a fixed static question. Optional:
    # leave unset/empty in .env to disable and go straight to the static
    # question. See question_gen/service.py.
    GROQ_MODEL_FALLBACK = os.getenv("GROQ_MODEL_FALLBACK", "")
    DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY", "")
    # "Sign in with Google" (see user/service.py's google_login). Empty
    # disables the feature with a clear error, never a silently-unverified
    # token.
    GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
    # Email verification for the password signup form (see
    # shared/mailer.py, user/service.py's register()/verify_email()).
    # Gmail SMTP with an App Password (needs 2FA enabled on that account):
    # Google Account > Security > 2-Step Verification > App passwords.
    SMTP_EMAIL = os.getenv("SMTP_EMAIL", "")
    SMTP_APP_PASSWORD = os.getenv("SMTP_APP_PASSWORD", "")
    FRONTEND_URL = os.getenv("CLIENT_URL", "http://localhost:3000").split(",")[0].strip()

    @staticmethod
    def jwt_delta():
        raw = Settings.JWT_EXPIRES_IN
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


settings = Settings()
