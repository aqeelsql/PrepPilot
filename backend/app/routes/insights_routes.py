from flask import Blueprint

from ..controllers.insights_controller import get_insights
from ..middleware.auth_middleware import login_required

insights_bp = Blueprint("insights", __name__)

insights_bp.add_url_rule("", endpoint="get_insights", view_func=login_required(get_insights), methods=["GET"])
insights_bp.add_url_rule("/", endpoint="get_insights_slash", view_func=login_required(get_insights), methods=["GET"])
