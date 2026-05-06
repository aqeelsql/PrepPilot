from flask import Blueprint

from ..controllers.history_controller import list_interviews
from ..middleware.auth_middleware import login_required

history_bp = Blueprint("history", __name__)

history_bp.add_url_rule("", endpoint="list_interviews", view_func=login_required(list_interviews), methods=["GET"])
history_bp.add_url_rule("/", endpoint="list_interviews_slash", view_func=login_required(list_interviews), methods=["GET"])
