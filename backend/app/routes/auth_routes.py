from flask import Blueprint

from ..controllers.auth_controller import get_me, login, logout, register
from ..middleware.auth_middleware import login_required

auth_bp = Blueprint("auth", __name__)

auth_bp.post("/register")(register)
auth_bp.post("/login")(login)
auth_bp.get("/me")(login_required(get_me))
auth_bp.post("/logout")(login_required(logout))
