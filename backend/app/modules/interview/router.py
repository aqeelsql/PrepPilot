import asyncio

from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, Form, UploadFile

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
    startDifficulty: str = Form(default=""),
    start_difficulty: str = Form(default=""),
    resumeFile: UploadFile | None = File(default=None),
    resume: UploadFile | None = File(default=None),
):
    file_storage = resumeFile or resume
    file_bytes = await file_storage.read() if file_storage else None
    filename = file_storage.filename if file_storage else None
    # service.create_setup does blocking network I/O (Groq LLM calls, resume
    # parsing) — run off the event loop thread so it can't stall every other
    # concurrent request (including the live-transcript WebSocket) for its
    # whole duration.
    return await asyncio.to_thread(
        service.create_setup,
        current_user,
        jobRole or job_role,
        jobDescription or job_description,
        file_bytes,
        filename,
        startDifficulty or start_difficulty,
    )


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


@router.post("/{session_id}/questions/{question_id}/asked")
def mark_question_asked(session_id: str, question_id: str, current_user: dict = Depends(get_current_user)):
    return service.mark_question_asked(current_user, session_id, question_id)


@router.post("/{session_id}/partial-transcript")
async def partial_transcript(session_id: str, current_user: dict = Depends(get_current_user), audio: UploadFile | None = File(default=None)):
    if not audio:
        return {"transcript": ""}
    audio_bytes = await audio.read()
    # Same reasoning as /answer below — this fires repeatedly (every ~800ms)
    # as a fallback while the live socket isn't connected, so a blocking
    # Deepgram call here on the event loop is even more damaging: it would
    # stall the whole server on a tight, repeating cadence.
    return await asyncio.to_thread(service.partial_transcript, current_user, session_id, audio_bytes)


@router.post("/{session_id}/answer")
async def submit_answer(
    session_id: str,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(get_current_user),
    questionId: str = Form(default=""),
    question_id: str = Form(default=""),
    # This answer's recording length in seconds, plus browser-clock
    # timestamps for response latency (question audio end, recording start).
    duration: str = Form(default=""),
    questionEndMs: str = Form(default=""),
    recordingStartMs: str = Form(default=""),
    # Per-answer camera summary (JSON) from the browser tracker; optional.
    vision: str = Form(default=""),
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
    # service.submit_answer does blocking Deepgram batch STT and (CPU-bound)
    # librosa batch analysis — both take real seconds. Left inline on the
    # event loop, this stalls every other concurrent connection on the
    # server, including the live-transcript WebSocket and a same-user
    # "End Interview" click, for the whole call.
    result, background_job = await asyncio.to_thread(
        service.submit_answer,
        current_user,
        session_id,
        questionId or question_id,
        live,
        audio_bytes,
        audio_mimetype,
        duration,
        questionEndMs or None,
        recordingStartMs or None,
        vision,
    )
    # Transcription of the full recording, audio analysis and the LLM
    # evaluation run after this response (with the next question) is sent,
    # so submitting is near-instant.
    background_tasks.add_task(background_job)
    return result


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
    background_tasks: BackgroundTasks,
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
    result = service.submit_voice_answer(current_user, sessionId or session_id, audio_bytes, audio_mimetype, duration)
    if result.get("answerId"):
        background_tasks.add_task(service.run_answer_evaluation, result["answerId"])
    return result


@router.post("/end")
def end_voice_interview(
    current_user: dict = Depends(get_current_user),
    session_id: str = Form(default=""),
    sessionId: str = Form(default=""),
):
    return service.end_voice_interview(current_user, sessionId or session_id)
