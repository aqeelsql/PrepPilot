"""
Debug-only: saves each answer's raw recorded audio (and buffered PCM) to
disk locally, for comparing what Deepgram heard against the original
recording — e.g. with scripts/replay_answer_audio.py.

Off by default. Reads DEBUG_SAVE_ANSWER_AUDIO live (not cached at import
time), the same pattern question_gen/judge.py uses for
QUESTION_JUDGE_ENABLED, so it can be flipped without a restart. Never
raises: a failure here must never break an interview, same spirit as
question_gen/repository.py's log_llm_usage.

Files land under backend/.debug-audio/<sessionId>/<answerId>.* — listed in
backend/.gitignore, never committed, never pushed.
"""

import json
import os
from pathlib import Path

from .utils import now_utc

BASE_DIR = Path(__file__).resolve().parent.parent.parent / ".debug-audio"

_EXTENSION_BY_MIMETYPE = {
    "webm": "webm",
    "ogg": "ogg",
    "wav": "wav",
    "mpeg": "mp3",
    "mp4": "mp4",
}


def enabled():
    return (os.getenv("DEBUG_SAVE_ANSWER_AUDIO") or "").strip().lower() in ("1", "true", "yes", "on")


def _extension_for(mimetype):
    mimetype = (mimetype or "").lower()
    for needle, extension in _EXTENSION_BY_MIMETYPE.items():
        if needle in mimetype:
            return extension
    return "bin"


def save_answer_audio(session_id, answer_id, audio_bytes=None, audio_mimetype=None, pcm_bytes=None, meta=None):
    """Best-effort; swallows every exception so a disk/permissions issue
    here can never break answer processing. No-op unless enabled()."""
    if not enabled():
        return
    try:
        folder = BASE_DIR / str(session_id)
        folder.mkdir(parents=True, exist_ok=True)

        if audio_bytes:
            (folder / f"{answer_id}.{_extension_for(audio_mimetype)}").write_bytes(audio_bytes)
        if pcm_bytes:
            # Raw 16-bit PCM mono @ 16kHz, no container — replay_answer_audio.py
            # wraps it in a WAV header before sending it to Deepgram.
            (folder / f"{answer_id}.pcm").write_bytes(pcm_bytes)

        sidecar = {"sessionId": str(session_id), "answerId": str(answer_id), "savedAt": now_utc().isoformat(), **(meta or {})}
        (folder / f"{answer_id}.json").write_text(json.dumps(sidecar, indent=2, default=str))
    except Exception as error:
        print(f"[Debug Audio] Not saved: {type(error).__name__}: {error}")


def warn_if_enabled():
    """Call once at app startup — this should never be on unnoticed."""
    if enabled():
        print(
            "[Debug Audio] DEBUG_SAVE_ANSWER_AUDIO is ON — raw answer audio is being "
            f"saved locally to {BASE_DIR} (gitignored, never pushed). "
            "Turn this off for anything other than local debugging."
        )
