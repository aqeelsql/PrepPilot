from functools import wraps

import jwt
from flask import current_app, jsonify, request

from ..models.user_model import UserModel
from ..utils import object_id


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        token = header.replace("Bearer ", "", 1).strip() if header.startswith("Bearer ") else ""
        if not token:
            return jsonify({"success": False, "message": "Access denied. No token provided."}), 401

        try:
            payload = jwt.decode(token, current_app.config["JWT_SECRET"], algorithms=["HS256"])
        except jwt.ExpiredSignatureError:
            return jsonify({"success": False, "message": "Token expired. Please log in again."}), 401
        except jwt.InvalidTokenError:
            return jsonify({"success": False, "message": "Invalid token."}), 401

        user_id = object_id(payload.get("id"))
        user = UserModel.find_by_id(user_id) if user_id else None
        if not user or not user.get("isActive", True):
            return jsonify({"success": False, "message": "Token is no longer valid. Please log in again."}), 401

        request.user = user
        return view(*args, **kwargs)

    return wrapped
