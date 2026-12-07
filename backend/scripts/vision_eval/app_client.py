"""Minimal HTTP client against the REAL local backend (same pattern as the
voice evaluation's app_client.py — a separate, self-contained copy here
since this is a separate repo, not a shared dependency)."""

import requests
from pymongo import MongoClient

import config

BASE_URL = f"{config.BACKEND_URL}/api"


def _db():
    return MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=5000).get_default_database()


def register_and_verify(email, password, full_name):
    resp = requests.post(f"{BASE_URL}/auth/register", json={"fullName": full_name, "email": email, "password": password})
    resp.raise_for_status()
    user_doc = _db().users.find_one({"email": email})
    if not user_doc or not user_doc.get("emailVerificationToken"):
        raise RuntimeError(f"No verification token for {email} — is SMTP configured?")
    verify = requests.post(f"{BASE_URL}/auth/verify-email", json={"token": user_doc["emailVerificationToken"]})
    verify.raise_for_status()
    return verify.json()["token"]


def create_session(token, job_role="Software Engineer", start_difficulty="medium", mode="mock"):
    resp = requests.post(
        f"{BASE_URL}/interview/setup", headers={"Authorization": f"Bearer {token}"},
        data={"jobRole": job_role, "startDifficulty": start_difficulty},
    )
    resp.raise_for_status()
    body = resp.json()
    session_id = body["sessionId"]
    requests.patch(f"{BASE_URL}/interview/{session_id}/mode", headers={"Authorization": f"Bearer {token}"}, json={"mode": mode}).raise_for_status()
    return session_id, body["firstQuestion"]["questionId"]


def end_interview(token, session_id):
    resp = requests.post(f"{BASE_URL}/interview/{session_id}/end", headers={"Authorization": f"Bearer {token}"})
    resp.raise_for_status()
    return resp.json()


def get_session_vision_fields(session_id):
    """Reads the persisted eyeContactScore/postureScore/emotionDistribution/
    nervousnessScore fields straight from the interviewsessions document —
    the one place vision data survives past the in-memory accumulator (see
    backend/app/modules/vision/repository.py's module docstring)."""
    from bson import ObjectId

    doc = _db().interviewsessions.find_one({"_id": ObjectId(session_id)})
    if not doc:
        return None
    return {
        "eyeContactScore": doc.get("eyeContactScore"),
        "postureScore": doc.get("postureScore"),
        "emotionDistribution": doc.get("emotionDistribution"),
        "nervousnessScore": doc.get("nervousnessScore"),
        "nervousnessSubscores": doc.get("nervousnessSubscores"),
        "visionTracked": doc.get("visionTracked"),
    }


def delete_account(token):
    resp = requests.delete(f"{BASE_URL}/user/account", headers={"Authorization": f"Bearer {token}"})
    resp.raise_for_status()
    return resp.json()
