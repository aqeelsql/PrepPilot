import logging
import sys

# Windows consoles default to cp1252; LLM output (e.g. U+2011 hyphens) would
# make print() raise inside question-generation try blocks and force fallbacks.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError, ServerSelectionTimeoutError

from .config import settings
from .database import init_db
from .shared import debug_audio
from .shared.errors import AppError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("prepPilot")

from .modules.admin.router import router as admin_router  # noqa: E402
from .modules.feedback.router import dashboard_router, history_router, insights_router
from .modules.feedback.router import interview_router as feedback_interview_router  # noqa: E402
from .modules.interview.router import router as interview_router  # noqa: E402
from .modules.question_gen.router import interview_router as question_gen_interview_router  # noqa: E402
from .modules.question_gen.router import jobs_router  # noqa: E402
from .modules.user.router import auth_router, user_router  # noqa: E402
from .modules.vision.router import router as vision_router  # noqa: E402
from .modules.voice.router import router as voice_router  # noqa: E402

app = FastAPI(title="PrepPilot API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.on_event("startup")
def on_startup():
    init_db()
    debug_audio.warn_if_enabled()
    logger.info("GROQ_API_KEY  : %s", ("SET (len=%d)" % len(settings.GROQ_API_KEY)) if settings.GROQ_API_KEY else "NOT SET — LLM questions disabled")
    logger.info("GROQ_MODEL    : %s", settings.GROQ_MODEL)
    logger.info("DEEPGRAM_KEY  : %s", "SET" if settings.DEEPGRAM_API_KEY else "NOT SET — STT disabled")


@app.get("/api/health")
def health():
    return {"success": True, "message": "PrepPilot FastAPI is running", "environment": settings.ENV_NAME}


# ---- module routers -------------------------------------------------------
# Preserves every existing public path from the Flask app, including the
# legacy /api/users alias.
app.include_router(auth_router, prefix="/api/auth")
app.include_router(user_router, prefix="/api/user")
app.include_router(user_router, prefix="/api/users")
app.include_router(jobs_router, prefix="/api/jobs")
app.include_router(question_gen_interview_router, prefix="/api/interview")
app.include_router(interview_router, prefix="/api/interview")
app.include_router(feedback_interview_router, prefix="/api/interview")
app.include_router(vision_router, prefix="/api/interview")
app.include_router(dashboard_router, prefix="/api/dashboard")
app.include_router(history_router, prefix="/api/interviews")
app.include_router(insights_router, prefix="/api/insights")
app.include_router(voice_router)
app.include_router(admin_router, prefix="/api/admin")


# ---- error handlers (mirrors Flask's @app.errorhandler blocks exactly) ---

@app.exception_handler(AppError)
def handle_app_error(request: Request, error: AppError):
    return JSONResponse(status_code=error.status_code, content={"success": False, "message": error.message})


@app.exception_handler(RequestValidationError)
def handle_validation_error(request: Request, error: RequestValidationError):
    return JSONResponse(status_code=400, content={"success": False, "message": "Invalid request."})


@app.exception_handler(ServerSelectionTimeoutError)
def handle_db_timeout(request: Request, error: ServerSelectionTimeoutError):
    return JSONResponse(status_code=503, content={"success": False, "message": "Database connection failed. Make sure MongoDB is running."})


@app.exception_handler(PyMongoError)
def handle_db_error(request: Request, error: PyMongoError):
    return JSONResponse(status_code=500, content={"success": False, "message": "Database error. Please try again."})


@app.exception_handler(404)
def handle_not_found(request: Request, error):
    return JSONResponse(status_code=404, content={"success": False, "message": "Route not found."})


@app.exception_handler(Exception)
def handle_unhandled(request: Request, error: Exception):
    logger.exception("Unhandled error")
    return JSONResponse(status_code=500, content={"success": False, "message": "Internal server error."})
