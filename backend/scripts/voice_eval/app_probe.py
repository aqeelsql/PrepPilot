"""Long-lived subprocess, run under the APP's OWN venv (backend/.venv) —
not voice_eval's — so Part A/E can call the app's real batch-STT/TTS
functions directly with zero new dependencies anywhere near the app's own
requirements.txt. Speaks newline-delimited JSON over stdin/stdout.

Importing app.config here replicates exactly what app.main does at real
server startup (load backend/.env into the process environment) — this
script never itself reads, prints or logs that file; it only runs the
app's own, already-existing bootstrap so stt_engine/tts can find
DEEPGRAM_API_KEY the same way they do in the real running server.
"""

import base64
import contextlib
import json
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings  # noqa: F401  (side effect: loads backend/.env)
from app.modules.voice import stt_engine
from app.modules.question_gen import tts as tts_engine


def handle(req):
    op = req.get("op")
    if op == "stt":
        audio_bytes = base64.b64decode(req["audio_b64"])
        result = stt_engine.transcribe_audio(
            audio_bytes, req.get("mimetype"), model=req.get("model"), language=req.get("language"),
        )
        return {"ok": True, "transcript": result["transcript"], "words": result["words"]}
    if op == "tts":
        audio_b64 = tts_engine.text_to_speech(req["text"])
        return {"ok": True, "audio_b64": audio_b64}
    if op == "config":
        return {
            "ok": True,
            "sttModel": os.getenv("DEEPGRAM_STT_MODEL", "nova-2"),
            "liveModel": os.getenv("DEEPGRAM_LIVE_MODEL", "nova-2"),
            "language": os.getenv("DEEPGRAM_LANGUAGE", "en-US"),
            "ttsModel": os.getenv("DEEPGRAM_TTS_MODEL") or "aura-orion-en",
            "endpointingMs": os.getenv("DEEPGRAM_ENDPOINTING_MS", "100"),
        }
    if op == "ping":
        return {"ok": True}
    return {"ok": False, "error": f"unknown op {op}"}


def main():
    sys.stdout.write(json.dumps({"ok": True, "ready": True}) + "\n")
    sys.stdout.flush()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            # stt_engine/tts print their own debug lines straight to
            # stdout — redirect those to stderr for the duration of the
            # call so they never corrupt this newline-delimited JSON
            # protocol (no app code is changed; we just don't let its
            # prints share our pipe).
            with contextlib.redirect_stdout(sys.stderr):
                resp = handle(json.loads(line))
        except Exception as error:
            resp = {"ok": False, "error": f"{type(error).__name__}: {error}"}
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
