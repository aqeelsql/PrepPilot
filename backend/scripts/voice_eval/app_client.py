"""HTTP + WebSocket client against the REAL local backend, acting exactly
like the browser would (same endpoints, same auth, same message shapes).
No app code is imported here — this talks to `run.py` over the network
only, so it works from voice_eval's own venv/dependencies.

Reads the throwaway test user's own email-verification token straight out
of the local dev MongoDB (the standard `mongodb://localhost:27017/prepPilot`
default — never backend/.env) since there is no app-code change allowed to
add a test-only bypass for that gate.
"""

import asyncio
import json
import time

import requests
import websockets
from pymongo import MongoClient

BASE_URL = "http://127.0.0.1:5001/api"
WS_URL = "ws://127.0.0.1:5001/api/interview/live-transcript"
MONGO_URI = "mongodb://localhost:27017/prepPilot"  # local dev default, see backend/.env.example
LIVE_SAMPLE_RATE = 16000


def _db():
    return MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000).get_default_database()


def register_and_verify(email, password, full_name):
    """Registers through the real API, then verifies the same way a click
    on the emailed link would — by reading that one account's own token
    from the local dev DB (read-only lookup, not a bypass of the gate: the
    real verify-email endpoint is still what marks it verified)."""
    resp = requests.post(f"{BASE_URL}/auth/register", json={"fullName": full_name, "email": email, "password": password})
    resp.raise_for_status()
    user_doc = _db().users.find_one({"email": email})
    if not user_doc or not user_doc.get("emailVerificationToken"):
        raise RuntimeError(f"No verification token found for {email} — was SMTP configured/registration successful?")
    verify = requests.post(f"{BASE_URL}/auth/verify-email", json={"token": user_doc["emailVerificationToken"]})
    verify.raise_for_status()
    return verify.json()["token"]


def create_session(token, job_role="Software Engineer", start_difficulty="medium", mode="mock"):
    """Setup already returns the first question — no second call needed.
    Also selects a mode (mirroring the real setup -> mode-select -> session
    flow) since the frontend's session page assumes one is set."""
    resp = requests.post(
        f"{BASE_URL}/interview/setup",
        headers={"Authorization": f"Bearer {token}"},
        data={"jobRole": job_role, "startDifficulty": start_difficulty},
    )
    resp.raise_for_status()
    body = resp.json()
    session_id = body["sessionId"]
    question_id = body["firstQuestion"]["questionId"]
    mode_resp = requests.patch(
        f"{BASE_URL}/interview/{session_id}/mode", headers={"Authorization": f"Bearer {token}"}, json={"mode": mode}
    )
    mode_resp.raise_for_status()
    return session_id, question_id


def submit_answer(token, session_id, question_id, live_transcript="", audio_bytes=None, audio_mimetype="audio/wav", duration=1.0):
    files = {}
    if audio_bytes is not None:
        files["audio"] = ("answer.wav", audio_bytes, audio_mimetype)
    resp = requests.post(
        f"{BASE_URL}/interview/{session_id}/answer",
        headers={"Authorization": f"Bearer {token}"},
        data={"questionId": question_id, "liveTranscript": live_transcript, "duration": str(duration)},
        files=files or None,
    )
    resp.raise_for_status()
    return resp.json()


def delete_account(token):
    resp = requests.delete(f"{BASE_URL}/user/account", headers={"Authorization": f"Bearer {token}"})
    resp.raise_for_status()
    return resp.json()


async def stream_live(token, pcm_bytes, session_id=None, chunk_ms=100, finalize=True):
    """Streams raw 16kHz mono s16le PCM over the real live-transcript
    WebSocket at real-time pace (chunk_ms per chunk, paced with
    asyncio.sleep — not fired all at once), exactly like the browser's
    MediaRecorder/AudioWorklet pipeline. Returns:
      {"final_transcript": str, "events": [...], "first_partial_s": float|None,
       "final_s": float|None, "chunks_sent": int, "bytes_sent": int}
    Timings are seconds from the first chunk being sent.
    """
    bytes_per_chunk = int(LIVE_SAMPLE_RATE * 2 * (chunk_ms / 1000))  # 16-bit mono
    params = f"token={token}"
    if session_id:
        params += f"&sessionId={session_id}"
    uri = f"{WS_URL}?{params}"

    events = []
    final_transcript_parts = []
    first_partial_s = None
    final_s = None
    chunks_sent = 0

    async with websockets.connect(uri, max_size=None) as ws:
        ready_raw = await ws.recv()
        ready = json.loads(ready_raw)
        if ready.get("type") != "ready":
            raise RuntimeError(f"Live socket did not become ready: {ready}")

        started = time.monotonic()

        async def sender():
            nonlocal chunks_sent
            for i in range(0, len(pcm_bytes), bytes_per_chunk):
                await ws.send(pcm_bytes[i:i + bytes_per_chunk])
                chunks_sent += 1
                await asyncio.sleep(chunk_ms / 1000)
            if finalize:
                await ws.send(json.dumps({"type": "finalize"}))

        async def receiver():
            nonlocal first_partial_s, final_s
            while True:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=15)
                except asyncio.TimeoutError:
                    break
                payload = json.loads(raw)
                events.append(payload)
                if payload.get("type") == "transcript":
                    if first_partial_s is None:
                        first_partial_s = time.monotonic() - started
                    if payload.get("isFinal") or payload.get("speechFinal"):
                        final_transcript_parts.append(payload.get("transcript", ""))
                elif payload.get("type") == "finalized":
                    final_s = time.monotonic() - started
                    break
                elif payload.get("type") == "error":
                    break

        await asyncio.gather(sender(), receiver())
        try:
            await ws.send(json.dumps({"type": "CloseStream"}))
        except Exception:
            pass

    return {
        "final_transcript": " ".join(p for p in final_transcript_parts if p).strip(),
        "events": events,
        "first_partial_s": first_partial_s,
        "final_s": final_s,
        "chunks_sent": chunks_sent,
        "bytes_sent": len(pcm_bytes),
    }
