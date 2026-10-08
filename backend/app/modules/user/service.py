import base64
import re

import bcrypt

from ...shared.errors import BadRequestError, UnauthorizedError
from ...shared.security import generate_token
from ...shared.utils import iso_date, now_utc, user_payload
from ..question_gen.service import parse_and_summarize_resume
from .repository import UserRepository


def _split_name(full_name):
    parts = (full_name or "").strip().split()
    return (parts[0] if parts else "", " ".join(parts[1:]))


def _hash_password(password):
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def _verify_password(password, password_hash):
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def _profile(user):
    payload = user_payload(user)
    return {
        **payload,
        "email": user.get("email"),
        "profilePicture": user.get("profilePicture"),
        "resume": user.get("resume"),
        "createdAt": iso_date(user.get("createdAt")),
        "lastLogin": iso_date(user.get("lastLogin")),
    }


# ---- auth -------------------------------------------------------------

def register(payload: dict):
    full_name = (payload.get("fullName") or payload.get("name") or "").strip()
    email = (payload.get("email") or "").lower().strip()
    password = payload.get("password") or ""

    if len(full_name) < 2:
        raise BadRequestError("Full name must be at least 2 characters.")
    if "@" not in email or "." not in email:
        raise BadRequestError("Please provide a valid email.")
    if len(password) < 8:
        raise BadRequestError("Password must be at least 8 characters.")
    if UserRepository.find_by_email(email):
        raise BadRequestError("An account with this email already exists.")

    first_name, last_name = _split_name(full_name)
    user = UserRepository.create(
        {
            "fullName": full_name,
            "firstName": first_name,
            "lastName": last_name,
            "email": email,
            "password": _hash_password(password),
            "lastLogin": now_utc(),
        }
    )

    return {
        "success": True,
        "message": "Account created successfully! Welcome to PrepPilot.",
        "token": generate_token(user["_id"]),
        "user": user_payload(user),
    }


def login(payload: dict):
    email = (payload.get("email") or "").lower().strip()
    password = payload.get("password") or ""
    user = UserRepository.find_by_email(email)

    if not user or not _verify_password(password, user.get("password", "")):
        raise UnauthorizedError("Invalid email or password.")
    if not user.get("isActive", True):
        raise UnauthorizedError("Account has been deactivated. Please contact support.")

    user = UserRepository.update_by_id(user["_id"], {"lastLogin": now_utc()})
    return {
        "success": True,
        "message": "Logged in successfully! Welcome back.",
        "token": generate_token(user["_id"]),
        "user": user_payload(user),
    }


def get_me(current_user: dict):
    return {"success": True, "user": user_payload(current_user)}


def logout():
    return {"success": True, "message": "Logged out successfully."}


# ---- profile / resume / account ---------------------------------------

def get_profile(current_user: dict):
    return _profile(current_user)


def update_profile(current_user: dict, payload: dict):
    first_name = (payload.get("firstName") or "").strip()
    last_name = (payload.get("lastName") or "").strip()
    full_name = (payload.get("fullName") or f"{first_name} {last_name}").strip()
    target_job_role = (payload.get("targetJobRole") or "").strip() or None
    linked_in = (payload.get("linkedIn") or "").strip() or None

    if not first_name and not full_name:
        raise BadRequestError("First name is required.")
    if linked_in and not re.match(r"^https?://(www\.)?linkedin\.com/.*", linked_in):
        raise BadRequestError("Please provide a valid LinkedIn URL.")

    if not first_name:
        parts = full_name.split()
        first_name = parts[0]
        last_name = " ".join(parts[1:])

    user = UserRepository.update_by_id(
        current_user["_id"],
        {
            "firstName": first_name,
            "lastName": last_name,
            "fullName": f"{first_name} {last_name}".strip(),
            "targetJobRole": target_job_role,
            "linkedIn": linked_in,
        },
    )
    return {"success": True, "message": "Profile updated successfully.", "user": _profile(user), **_profile(user)}


def upload_avatar(current_user: dict, file_bytes: bytes, mimetype: str):
    if not (mimetype or "").startswith("image/"):
        raise BadRequestError("Please upload an image file.")

    encoded = base64.b64encode(file_bytes).decode("utf-8")
    avatar_url = f"data:{mimetype};base64,{encoded}"
    user = UserRepository.update_by_id(current_user["_id"], {"avatarUrl": avatar_url, "profilePicture": avatar_url})
    return {"success": True, "message": "Avatar updated successfully.", "avatarUrl": avatar_url, "user": _profile(user)}


def get_resume(current_user: dict):
    resume = current_user.get("resume")
    if not resume or not resume.get("isActive"):
        return None
    return {**resume, "uploadedAt": iso_date(resume.get("uploadedAt"))}


def upload_resume(current_user: dict, file_bytes: bytes, filename: str, file_size: int):
    filename = filename or "resume"
    if not filename.lower().endswith((".pdf", ".docx")):
        raise BadRequestError("Only PDF or DOCX resumes are supported.")
    if file_size > 10 * 1024 * 1024:
        raise BadRequestError("Resume must be 10MB or smaller.")

    parsed = parse_and_summarize_resume(file_bytes, filename, current_user.get("targetJobRole") or "general")
    if not parsed.get("isResume"):
        raise BadRequestError(
            "That file doesn't look like a resume or CV. Please upload your actual resume (PDF or DOCX)."
        )
    resume = {
        "fileName": filename,
        "fileSize": file_size,
        "uploadedAt": now_utc(),
        "isActive": True,
        "url": None,
        "summary": parsed["resumeSummary"],
        "charactersExtracted": parsed["charactersExtracted"],
    }
    UserRepository.update_by_id(current_user["_id"], {"resume": resume})
    response_resume = {**resume, "uploadedAt": iso_date(resume["uploadedAt"])}
    return {"success": True, "message": "Resume uploaded successfully.", "resume": response_resume, **response_resume}


def delete_resume(current_user: dict):
    resume = {"fileName": None, "fileSize": None, "uploadedAt": None, "isActive": False, "url": None, "summary": "", "charactersExtracted": 0}
    UserRepository.update_by_id(current_user["_id"], {"resume": resume})
    return {"success": True, "message": "Resume deleted successfully."}


def update_password(current_user: dict, payload: dict):
    current_password = payload.get("currentPassword") or ""
    new_password = payload.get("newPassword") or ""

    if not current_password or not new_password:
        raise BadRequestError("Current and new password are required.")
    if len(new_password) < 8:
        raise BadRequestError("New password must be at least 8 characters.")
    if not _verify_password(current_password, current_user.get("password", "")):
        raise UnauthorizedError("Current password is incorrect.")

    UserRepository.update_by_id(current_user["_id"], {"password": _hash_password(new_password)})
    return {"success": True, "message": "Password changed successfully."}


def delete_sessions(current_user: dict):
    # Cross-module call: `interview` owns interviewsessions/questions/answers,
    # so cascading deletes go through its service instead of touching those
    # collections here. NOTE: interview.service does not exist yet — this
    # will raise ImportError until the `interview` module is migrated next.
    from ..interview.service import delete_all_sessions_for_user

    delete_all_sessions_for_user(current_user["_id"])
    return {"success": True, "message": "All interview sessions deleted successfully."}


def delete_account(current_user: dict):
    delete_sessions(current_user)
    UserRepository.delete_by_id(current_user["_id"])
    return {"success": True, "message": "Account deleted successfully."}
