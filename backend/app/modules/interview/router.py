from fastapi import APIRouter, Body, Depends, File, Form, UploadFile

from ..user.dependencies import get_current_user
from . import service

router = APIRouter(tags=["interview"])


@router.post("/setup", status_code=201)
async def create_setup(
    current_user: dict = Depends(get_current_user),
    jobRole: str = Form(default=""),
    job_role: str = Form(default=""),
    jobDescription: str = Form(default=""),
    job_description: str = Form(default=""),
    resumeFile: UploadFile | None = File(default=None),
    resume: UploadFile | None = File(default=None),
):
    file_storage = resumeFile or resume
    file_bytes = await file_storage.read() if file_storage else None
    filename = file_storage.filename if file_storage else None
    return service.create_setup(current_user, jobRole or job_role, jobDescription or job_description, file_bytes, filename)


@router.patch("/{session_id}/mode")
def select_mode(session_id: str, payload: dict = Body(default={}), current_user: dict = Depends(get_current_user)):
    return service.select_mode(current_user, session_id, payload.get("mode"))


@router.get("/{session_id}/questions")
def get_questions(session_id: str, current_user: dict = Depends(get_current_user)):
    return service.get_questions(current_user, session_id)


@router.post("/{session_id}/questions/prefetch")
def prefetch_next_question(session_id: str, payload: dict = Body(default={}), current_user: dict = Depends(get_current_user)):
    current_order = payload.get("currentOrder") or payload.get("current_order") or 0
    question_id = payload.get("questionId") or payload.get("question_id")
    return service.prefetch_next_question(current_user, session_id, current_order, question_id)


@router.get("/{session_id}/questions/{question_id}/audio")
def get_question_audio(session_id: str, question_id: str, current_user: dict = Depends(get_current_user)):
    return service.get_question_audio(current_user, session_id, question_id)


@router.post("/{session_id}/partial-transcript")
async def partial_transcript(session_id: str, current_user: dict = Depends(get_current_user), audio: UploadFile | None = File(default=None)):
    if not audio:
        return {"transcript": ""}
    audio_bytes = await audio.read()
    return service.partial_transcript(current_user, session_id, audio_bytes)


@router.post("/{session_id}/answer")
async def submit_answer(
    session_id: str,
    current_user: dict = Depends(get_current_user),
    questionId: str = Form(default=""),
    question_id: str = Form(default=""),
    duration: str = Form(default="0"),
    liveTranscript: str = Form(default=""),
    live_transcript: str = Form(default=""),
    transcript: str = Form(default=""),
    audio: UploadFile | None = File(default=None),
    file: UploadFile | None = File(default=None),
):
    file_storage = audio or file
    audio_bytes = await file_storage.read() if file_storage else None
    audio_mimetype = file_storage.content_type if file_storage else None
    live = liveTranscript or live_transcript or transcript
    return service.submit_answer(
        current_user,
        session_id,
        questionId or question_id,
        live,
        audio_bytes,
        audio_mimetype,
        duration,
    )


@router.post("/{session_id}/end")
def end_interview(session_id: str, current_user: dict = Depends(get_current_user)):
    return service.end_interview(current_user, session_id)


# GET /{session_id}/summary and /{session_id}/report are owned by the
# `feedback` module's router (see app/modules/feedback/router.py), even
# though the URLs stay under /api/interview/* for frontend compatibility.


# ---- legacy "voice interview" flow (session id in body, not path) --------

@router.post("/start")
async def start_voice_interview(
    current_user: dict = Depends(get_current_user),
    jobRole: str = Form(default=""),
    job_role: str = Form(default=""),
    jobDescription: str = Form(default=""),
    job_description: str = Form(default=""),
    resume: UploadFile | None = File(default=None),
    resumeFile: UploadFile | None = File(default=None),
):
    file_storage = resume or resumeFile
    file_bytes = await file_storage.read() if file_storage else None
    filename = file_storage.filename if file_storage else None
    return service.start_voice_interview(current_user, jobRole or job_role, jobDescription or job_description, file_bytes, filename)


@router.post("/answer")
async def submit_voice_answer(
    current_user: dict = Depends(get_current_user),
    session_id: str = Form(default=""),
    sessionId: str = Form(default=""),
    duration: str = Form(default="0"),
    audio: UploadFile | None = File(default=None),
    file: UploadFile | None = File(default=None),
):
    file_storage = audio or file
    audio_bytes = await file_storage.read() if file_storage else None
    audio_mimetype = file_storage.content_type if file_storage else None
    return service.submit_voice_answer(current_user, sessionId or session_id, audio_bytes, audio_mimetype, duration)


@router.post("/end")
def end_voice_interview(
    current_user: dict = Depends(get_current_user),
    session_id: str = Form(default=""),
    sessionId: str = Form(default=""),
):
    return service.end_voice_interview(current_user, sessionId or session_id)
