from fastapi import APIRouter, Depends, File, Form, UploadFile

from ...shared.errors import BadRequestError
from ..user.dependencies import get_current_user
from . import service

# Mounted at /api/jobs in main.py.
jobs_router = APIRouter(tags=["question_gen"])

# Mounted at /api/interview in main.py — these two routes are question_gen
# logic (resume parsing, LLM smoke test) that happened to live under
# interview_routes.py in the old Flask app. Paths are unchanged so the
# frontend needs no updates.
interview_router = APIRouter(tags=["question_gen"])


@jobs_router.get("/roles")
def roles(current_user: dict = Depends(get_current_user)):
    return service.list_roles()


@interview_router.post("/upload-resume")
async def upload_resume_context(
    current_user: dict = Depends(get_current_user),
    resume: UploadFile | None = File(default=None),
    resumeFile: UploadFile | None = File(default=None),
    jobRole: str = Form(default=""),
    job_role: str = Form(default=""),
):
    file_storage = resume or resumeFile
    if not file_storage:
        raise BadRequestError("Resume file is required.")
    filename = file_storage.filename or "resume"
    if not filename.lower().endswith((".pdf", ".docx")):
        raise BadRequestError("Only PDF or DOCX resumes are supported.")
    file_bytes = await file_storage.read()
    if len(file_bytes) > 10 * 1024 * 1024:
        raise BadRequestError("Resume must be 10MB or smaller.")
    role = jobRole or job_role or "general"
    parsed = service.parse_and_summarize_resume(file_bytes, filename, role)
    if not parsed.get("isResume"):
        raise BadRequestError(
            "That file doesn't look like a resume or CV. Please upload your actual resume (PDF or DOCX)."
        )
    return {
        "success": True,
        "resume_summary": parsed["resumeSummary"],
        "resumeSummary": parsed["resumeSummary"],
        "characters_extracted": parsed["charactersExtracted"],
        "charactersExtracted": parsed["charactersExtracted"],
    }


@interview_router.get("/test-llm")
def test_llm():
    """Quick health check - confirms the LLM is reachable and generating questions. No auth, matches Flask."""
    import os

    key = os.getenv("GROQ_API_KEY", "")
    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    if not key:
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=500, content={"ok": False, "error": "GROQ_API_KEY not set"})
    try:
        question = service.generate_question("Software Engineer", "", [])
        return {"ok": True, "model": model, "question": question}
    except Exception as error:
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=500, content={"ok": False, "error": f"{type(error).__name__}: {error}"})
