import base64
import os
import re

import bcrypt
from flask import jsonify, request

from ..models.interview_model import AnswerModel, InterviewSessionModel, QuestionModel
from ..models.user_model import UserModel
from ..services.resume_parser import parse_and_summarize
from ..utils import iso_date, now_utc, user_payload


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


def _file_size(file_storage):
    try:
        position = file_storage.stream.tell()
        file_storage.stream.seek(0, os.SEEK_END)
        size = file_storage.stream.tell()
        file_storage.stream.seek(position)
        return size
    except Exception:
        return 0


def _hash_password(password):
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def _verify_password(password, password_hash):
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def get_profile():
    return jsonify(_profile(request.user))


def update_profile():
    payload = request.get_json(silent=True) or {}
    first_name = (payload.get("firstName") or "").strip()
    last_name = (payload.get("lastName") or "").strip()
    full_name = (payload.get("fullName") or f"{first_name} {last_name}").strip()
    target_job_role = (payload.get("targetJobRole") or "").strip() or None
    linked_in = (payload.get("linkedIn") or "").strip() or None

    if not first_name and not full_name:
        return jsonify({"success": False, "message": "First name is required."}), 400
    if linked_in and not re.match(r"^https?://(www\.)?linkedin\.com/.*", linked_in):
        return jsonify({"success": False, "message": "Please provide a valid LinkedIn URL."}), 400

    if not first_name:
        parts = full_name.split()
        first_name = parts[0]
        last_name = " ".join(parts[1:])

    user = UserModel.update_by_id(
        request.user["_id"],
        {
            "firstName": first_name,
            "lastName": last_name,
            "fullName": f"{first_name} {last_name}".strip(),
            "targetJobRole": target_job_role,
            "linkedIn": linked_in,
        },
    )
    return jsonify({"success": True, "message": "Profile updated successfully.", "user": _profile(user), **_profile(user)})


def upload_avatar():
    file_storage = request.files.get("avatar") or next(iter(request.files.values()), None)
    if not file_storage:
        return jsonify({"success": False, "message": "Avatar image is required."}), 400
    if not (file_storage.mimetype or "").startswith("image/"):
        return jsonify({"success": False, "message": "Please upload an image file."}), 400

    encoded = base64.b64encode(file_storage.read()).decode("utf-8")
    avatar_url = f"data:{file_storage.mimetype};base64,{encoded}"
    user = UserModel.update_by_id(request.user["_id"], {"avatarUrl": avatar_url, "profilePicture": avatar_url})
    return jsonify({"success": True, "message": "Avatar updated successfully.", "avatarUrl": avatar_url, "user": _profile(user)})


def get_resume():
    resume = request.user.get("resume")
    if not resume or not resume.get("isActive"):
        return jsonify(None)
    return jsonify({**resume, "uploadedAt": iso_date(resume.get("uploadedAt"))})


def upload_resume():
    file_storage = request.files.get("resume") or request.files.get("resumeFile") or next(iter(request.files.values()), None)
    if not file_storage:
        return jsonify({"success": False, "message": "Resume file is required."}), 400

    filename = file_storage.filename or "resume"
    if not filename.lower().endswith((".pdf", ".docx", ".txt")):
        return jsonify({"success": False, "message": "Only PDF, DOCX, and TXT resumes are supported."}), 400

    size = _file_size(file_storage)
    if size > 10 * 1024 * 1024:
        return jsonify({"success": False, "message": "Resume must be 10MB or smaller."}), 400

    parsed = parse_and_summarize(file_storage, request.user.get("targetJobRole") or "general")
    resume = {
        "fileName": filename,
        "fileSize": size,
        "uploadedAt": now_utc(),
        "isActive": True,
        "url": None,
        "summary": parsed["resumeSummary"],
        "charactersExtracted": parsed["charactersExtracted"],
    }
    UserModel.update_by_id(request.user["_id"], {"resume": resume})
    response_resume = {**resume, "uploadedAt": iso_date(resume["uploadedAt"])}
    return jsonify({"success": True, "message": "Resume uploaded successfully.", "resume": response_resume, **response_resume})


def delete_resume():
    resume = {"fileName": None, "fileSize": None, "uploadedAt": None, "isActive": False, "url": None, "summary": "", "charactersExtracted": 0}
    UserModel.update_by_id(request.user["_id"], {"resume": resume})
    return jsonify({"success": True, "message": "Resume deleted successfully."})


def update_password():
    payload = request.get_json(silent=True) or {}
    current_password = payload.get("currentPassword") or ""
    new_password = payload.get("newPassword") or ""

    if not current_password or not new_password:
        return jsonify({"success": False, "message": "Current and new password are required."}), 400
    if len(new_password) < 8:
        return jsonify({"success": False, "message": "New password must be at least 8 characters."}), 400
    if not _verify_password(current_password, request.user.get("password", "")):
        return jsonify({"success": False, "message": "Current password is incorrect."}), 401

    UserModel.update_by_id(request.user["_id"], {"password": _hash_password(new_password)})
    return jsonify({"success": True, "message": "Password changed successfully."})


def delete_sessions():
    sessions = list(InterviewSessionModel.collection().find({"userId": request.user["_id"]}, {"_id": 1}))
    session_ids = [session["_id"] for session in sessions]
    if session_ids:
        QuestionModel.delete_for_sessions(session_ids)
        AnswerModel.delete_for_sessions(session_ids)
    InterviewSessionModel.delete_many_for_user(request.user["_id"])
    return jsonify({"success": True, "message": "All interview sessions deleted successfully."})


def delete_account():
    delete_sessions()
    UserModel.delete_by_id(request.user["_id"])
    return jsonify({"success": True, "message": "Account deleted successfully."})
