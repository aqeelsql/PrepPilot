import base64
import re
import secrets
from datetime import timedelta, timezone

import bcrypt
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from ...config import settings
from ...shared import mailer
from ...shared.errors import BadRequestError, ServiceUnavailableError, UnauthorizedError
from ...shared.security import generate_token
from ...shared.utils import iso_date, now_utc, user_payload
from ..question_gen.service import parse_and_summarize_resume
from .repository import UserRepository

_google_request = google_requests.Request()
VERIFICATION_TOKEN_TTL = timedelta(hours=24)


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

def _send_verification_email(user, token):
    link = f"{settings.FRONTEND_URL}/verify-email?token={token}"
    mailer.send_email(
        user["email"],
        "Verify your PrepPilot email",
        f"<p>Hi {user.get('firstName') or 'there'},</p>"
        f'<p>Click the link below to verify your email and activate your PrepPilot account:</p>'
        f'<p><a href="{link}">{link}</a></p>'
        f"<p>This link expires in 24 hours. If you didn't create a PrepPilot account, you can ignore this email.</p>",
    )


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
    token = secrets.token_urlsafe(32)
    user = UserRepository.create(
        {
            "fullName": full_name,
            "firstName": first_name,
            "lastName": last_name,
            "email": email,
            "password": _hash_password(password),
            "emailVerified": False,
            "emailVerificationToken": token,
            "emailVerificationExpires": now_utc() + VERIFICATION_TOKEN_TTL,
        }
    )
    _send_verification_email(user, token)

    return {
        "success": True,
        "message": "Account created! Check your email for a verification link before signing in.",
        "verificationRequired": True,
    }


def login(payload: dict):
    email = (payload.get("email") or "").lower().strip()
    password = payload.get("password") or ""
    user = UserRepository.find_by_email(email)

    if not user or not _verify_password(password, user.get("password", "")):
        raise UnauthorizedError("Invalid email or password.")
    if not user.get("isActive", True):
        raise UnauthorizedError("Account has been deactivated. Please contact support.")
    # Only an explicit False blocks — a doc with no emailVerified field at
    # all predates this feature and is grandfathered in as verified.
    if user.get("emailVerified") is False:
        raise UnauthorizedError("Please verify your email before signing in. Check your inbox for the verification link.")

    user = UserRepository.update_by_id(user["_id"], {"lastLogin": now_utc()})
    return {
        "success": True,
        "message": "Logged in successfully! Welcome back.",
        "token": generate_token(user["_id"]),
        "user": user_payload(user),
    }


def verify_email(payload: dict):
    token = (payload.get("token") or "").strip()
    if not token:
        raise BadRequestError("Missing verification token.")

    user = UserRepository.find_by_verification_token(token)
    if not user:
        raise BadRequestError("Invalid or expired verification link.")

    expires = user.get("emailVerificationExpires")
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if not expires or now_utc() > expires:
        raise BadRequestError("This verification link has expired. Please request a new one.")

    user = UserRepository.update_by_id(
        user["_id"],
        {"emailVerified": True, "emailVerificationToken": None, "emailVerificationExpires": None, "lastLogin": now_utc()},
    )
    return {
        "success": True,
        "message": "Email verified! You're all set.",
        "token": generate_token(user["_id"]),
        "user": user_payload(user),
    }


def resend_verification(payload: dict):
    email = (payload.get("email") or "").lower().strip()
    user = UserRepository.find_by_email(email)
    # Same response whether or not the account exists/is already verified —
    # this endpoint must not be usable to probe which emails are registered.
    if user and user.get("emailVerified") is False:
        token = secrets.token_urlsafe(32)
        user = UserRepository.update_by_id(
            user["_id"], {"emailVerificationToken": token, "emailVerificationExpires": now_utc() + VERIFICATION_TOKEN_TTL}
        )
        _send_verification_email(user, token)
    return {"success": True, "message": "If that email needs verification, we've sent a new link."}


def google_login(payload: dict):
    """Sign in (or register, or link to an existing password account with the
    same email) with a Google ID token minted client-side by Google Identity
    Services. We never see a password or a Google secret — the token itself
    is cryptographically verified against Google's own public keys."""
    if not settings.GOOGLE_CLIENT_ID:
        raise ServiceUnavailableError("Google sign-in is not configured.")

    token = (payload.get("idToken") or payload.get("credential") or "").strip()
    if not token:
        raise BadRequestError("Missing Google credential.")

    try:
        claims = google_id_token.verify_oauth2_token(token, _google_request, settings.GOOGLE_CLIENT_ID)
    except ValueError:
        raise UnauthorizedError("Invalid Google credential.")

    email = (claims.get("email") or "").lower().strip()
    if not email or not claims.get("email_verified"):
        raise UnauthorizedError("Google account has no verified email.")

    user = UserRepository.find_by_email(email)
    if user:
        if not user.get("isActive", True):
            raise UnauthorizedError("Account has been deactivated. Please contact support.")
        # Auto-link: a password account signing in with Google for the first
        # time just gains a googleId (and, since Google already verified
        # this email, emailVerified — unblocking its password login too).
        user = UserRepository.update_by_id(
            user["_id"], {"googleId": claims.get("sub"), "emailVerified": True, "lastLogin": now_utc()}
        )
    else:
        full_name = (claims.get("name") or email.split("@")[0]).strip()
        first_name, last_name = _split_name(full_name)
        user = UserRepository.create(
            {
                "fullName": full_name,
                "firstName": first_name,
                "lastName": last_name,
                "email": email,
                "password": None,
                "googleId": claims.get("sub"),
                "emailVerified": True,
                "profilePicture": claims.get("picture"),
                "lastLogin": now_utc(),
            }
        )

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


def delete_avatar(current_user: dict):
    user = UserRepository.update_by_id(current_user["_id"], {"avatarUrl": None, "profilePicture": None})
    return {"success": True, "message": "Avatar removed successfully.", "user": _profile(user)}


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
