from flask import Blueprint

from ..controllers.user_controller import (
    delete_account,
    delete_resume,
    delete_sessions,
    get_profile,
    get_resume,
    update_password,
    update_profile,
    upload_avatar,
    upload_resume,
)
from ..middleware.auth_middleware import login_required

user_bp = Blueprint("user", __name__)

user_bp.get("/profile")(login_required(get_profile))
user_bp.put("/profile")(login_required(update_profile))
user_bp.post("/avatar")(login_required(upload_avatar))
user_bp.get("/resume")(login_required(get_resume))
user_bp.post("/resume")(login_required(upload_resume))
user_bp.delete("/resume")(login_required(delete_resume))
user_bp.put("/password")(login_required(update_password))
user_bp.add_url_rule("/change-password", endpoint="change_password", view_func=login_required(update_password), methods=["PUT"])
user_bp.delete("/sessions")(login_required(delete_sessions))
user_bp.delete("/account")(login_required(delete_account))
