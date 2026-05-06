import bcrypt
import jwt
from flask import current_app, jsonify, request

from ..models.user_model import UserModel
from ..utils import now_utc, user_payload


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


def _generate_token(user_id):
    expires_at = now_utc() + current_app.config["JWT_EXPIRES_IN_DELTA"]
    return jwt.encode({"id": str(user_id), "exp": expires_at}, current_app.config["JWT_SECRET"], algorithm="HS256")


def register():
    payload = request.get_json(silent=True) or {}
    full_name = (payload.get("fullName") or payload.get("name") or "").strip()
    email = (payload.get("email") or "").lower().strip()
    password = payload.get("password") or ""

    if len(full_name) < 2:
        return jsonify({"success": False, "message": "Full name must be at least 2 characters."}), 400
    if "@" not in email or "." not in email:
        return jsonify({"success": False, "message": "Please provide a valid email."}), 400
    if len(password) < 8:
        return jsonify({"success": False, "message": "Password must be at least 8 characters."}), 400
    if UserModel.find_by_email(email):
        return jsonify({"success": False, "message": "An account with this email already exists."}), 400

    first_name, last_name = _split_name(full_name)
    user = UserModel.create(
        {
            "fullName": full_name,
            "firstName": first_name,
            "lastName": last_name,
            "email": email,
            "password": _hash_password(password),
            "lastLogin": now_utc(),
        }
    )

    return (
        jsonify(
            {
                "success": True,
                "message": "Account created successfully! Welcome to PrepPilot.",
                "token": _generate_token(user["_id"]),
                "user": user_payload(user),
            }
        ),
        201,
    )


def login():
    payload = request.get_json(silent=True) or {}
    email = (payload.get("email") or "").lower().strip()
    password = payload.get("password") or ""
    user = UserModel.find_by_email(email)

    if not user or not _verify_password(password, user.get("password", "")):
        return jsonify({"success": False, "message": "Invalid email or password."}), 401
    if not user.get("isActive", True):
        return jsonify({"success": False, "message": "Account has been deactivated. Please contact support."}), 401

    user = UserModel.update_by_id(user["_id"], {"lastLogin": now_utc()})
    return jsonify(
        {
            "success": True,
            "message": "Logged in successfully! Welcome back.",
            "token": _generate_token(user["_id"]),
            "user": user_payload(user),
        }
    )


def get_me():
    return jsonify({"success": True, "user": user_payload(request.user)})


def logout():
    return jsonify({"success": True, "message": "Logged out successfully."})
