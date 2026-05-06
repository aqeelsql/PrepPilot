from flask import Blueprint

from ..controllers.dashboard_controller import get_stats
from ..middleware.auth_middleware import login_required

dashboard_bp = Blueprint("dashboard", __name__)

dashboard_bp.get("/stats")(login_required(get_stats))
