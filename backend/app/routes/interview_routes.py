import os

from flask import Blueprint, jsonify

from ..controllers.interview_controller import (
    create_setup,
    end_interview,
    end_voice_interview,
    get_question_audio,
    get_questions,
    get_report,
    get_summary,
    partial_transcript,
    prefetch_next_question,
    select_mode,
    start_voice_interview,
    submit_answer,
    submit_voice_answer,
    upload_resume_context,
)
from ..middleware.auth_middleware import login_required

interview_bp = Blueprint("interview", __name__)


@interview_bp.get("/test-llm")
def test_llm():
    """Quick health check - confirms the LLM is reachable and generating questions."""
    from ..services.question_generator import generate_question

    key = os.getenv("GROQ_API_KEY", "")
    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    if not key:
        return jsonify({"ok": False, "error": "GROQ_API_KEY not set"}), 500
    try:
        question = generate_question("Software Engineer", "", [])
        return jsonify({"ok": True, "model": model, "question": question})
    except Exception as error:
        return jsonify({"ok": False, "error": f"{type(error).__name__}: {error}"}), 500


interview_bp.post("/setup")(login_required(create_setup))
interview_bp.post("/upload-resume")(login_required(upload_resume_context))
interview_bp.post("/start")(login_required(start_voice_interview))
interview_bp.post("/answer")(login_required(submit_voice_answer))
interview_bp.post("/end")(login_required(end_voice_interview))
interview_bp.patch("/<session_id>/mode")(login_required(select_mode))
interview_bp.get("/<session_id>/questions")(login_required(get_questions))
interview_bp.post("/<session_id>/questions/prefetch")(login_required(prefetch_next_question))
interview_bp.get("/<session_id>/questions/<question_id>/audio")(login_required(get_question_audio))
interview_bp.post("/<session_id>/partial-transcript")(login_required(partial_transcript))
interview_bp.post("/<session_id>/answer")(login_required(submit_answer))
interview_bp.post("/<session_id>/end")(login_required(end_interview))
interview_bp.get("/<session_id>/summary")(login_required(get_summary))
interview_bp.get("/<session_id>/report")(login_required(get_report))
