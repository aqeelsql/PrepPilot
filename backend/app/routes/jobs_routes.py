from flask import Blueprint, jsonify

from ..middleware.auth_middleware import login_required

jobs_bp = Blueprint("jobs", __name__)


@jobs_bp.get("/roles")
@login_required
def roles():
    return jsonify(
        [
            "Software Engineer",
            "Frontend Developer",
            "Backend Developer",
            "Full Stack Developer",
            "Data Analyst",
            "Data Scientist",
            "Machine Learning Engineer",
            "Cybersecurity Analyst",
            "Product Manager",
            "Project Manager",
            "HR Interview",
            "Fresh Graduate",
        ]
    )
