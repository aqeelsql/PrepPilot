import logging
import os

from flask import Flask, jsonify
from flask_cors import CORS
from pymongo.errors import PyMongoError, ServerSelectionTimeoutError
from werkzeug.exceptions import HTTPException

from .config import Config
from .extensions import init_db, sock

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
from .routes.auth_routes import auth_bp
from .routes.dashboard_routes import dashboard_bp
from .routes.history_routes import history_bp
from .routes.insights_routes import insights_bp
from .routes.interview_routes import interview_bp
from .routes.jobs_routes import jobs_bp
from .routes.user_routes import user_bp


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    app.config["JWT_EXPIRES_IN_DELTA"] = Config.jwt_delta()

    CORS(
        app,
        origins=Config.allowed_origins(),
        supports_credentials=True,
        allow_headers=["Content-Type", "Authorization"],
        methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    )
    init_db(app)
    sock.init_app(app)

    # Import WebSocket routes after sock is attached to the Flask app.
    from .routes import websocket_routes  # noqa: F401

    # Startup diagnostics — visible in the Flask console
    groq_key = os.getenv("GROQ_API_KEY", "")
    groq_model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    deepgram_key = os.getenv("DEEPGRAM_API_KEY", "")
    app.logger.info("GROQ_API_KEY  : %s", ("SET (len=%d)" % len(groq_key)) if groq_key else "NOT SET — LLM questions disabled")
    app.logger.info("GROQ_MODEL    : %s", groq_model)
    app.logger.info("DEEPGRAM_KEY  : %s", ("SET" if deepgram_key else "NOT SET — STT disabled"))

    @app.get("/api/health")
    def health():
        return jsonify(
            {
                "success": True,
                "message": "PrepPilot Flask API is running",
                "environment": app.config["ENV_NAME"],
            }
        )

    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(user_bp, url_prefix="/api/user")
    app.register_blueprint(user_bp, url_prefix="/api/users", name="users_alias")
    app.register_blueprint(dashboard_bp, url_prefix="/api/dashboard")
    app.register_blueprint(interview_bp, url_prefix="/api/interview")
    app.register_blueprint(history_bp, url_prefix="/api/interviews")
    app.register_blueprint(insights_bp, url_prefix="/api/insights")
    app.register_blueprint(jobs_bp, url_prefix="/api/jobs")

    @app.errorhandler(404)
    def not_found(error):
        return jsonify({"success": False, "message": "Route not found."}), 404

    @app.errorhandler(Exception)
    def handle_error(error):
        if isinstance(error, ServerSelectionTimeoutError):
            return jsonify({"success": False, "message": "Database connection failed. Make sure MongoDB is running."}), 503
        if isinstance(error, PyMongoError):
            return jsonify({"success": False, "message": "Database error. Please try again."}), 500

        status = error.code if isinstance(error, HTTPException) else getattr(error, "status_code", 500)
        message = error.description if isinstance(error, HTTPException) else str(error)
        if status == 500:
            message = "Internal server error."
        return jsonify({"success": False, "message": message}), status

    return app
