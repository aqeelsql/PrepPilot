import json
import os
import queue
import threading

import logging

import jwt
from deepgram import DeepgramClient, DeepgramClientOptions, LiveOptions, LiveTranscriptionEvents
from flask import current_app, request

from ..extensions import sock
from ..models.interview_model import InterviewSessionModel
from ..models.user_model import UserModel
from ..services.stt_vocabulary import build_deepgram_keywords
from ..utils import object_id


def _send_json(ws, payload):
    ws.send(json.dumps(payload))


def _authenticate_socket():
    token = (request.args.get("token") or "").strip()
    if not token:
        return None, None, "Access denied. No token provided."

    try:
        payload = jwt.decode(token, current_app.config["JWT_SECRET"], algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        return None, None, "Token expired. Please log in again."
    except jwt.InvalidTokenError:
        return None, None, "Invalid token."

    user_id = object_id(payload.get("id"))
    user = UserModel.find_by_id(user_id) if user_id else None
    if not user or not user.get("isActive", True):
        return None, None, "Token is no longer valid. Please log in again."

    session_id = request.args.get("sessionId") or request.args.get("session_id")
    session = InterviewSessionModel.find_owned(session_id, user["_id"]) if session_id else None
    if session_id and not session:
        return None, None, "Interview session not found."

    return user, session, None


def _extract_transcript(result):
    try:
        alternatives = result.channel.alternatives if result.channel else []
        if not alternatives:
            return ""
        return (alternatives[0].transcript or "").strip()
    except Exception:
        return ""


def _ready_payload(sample_rate):
    return {
        "type": "ready",
        "encoding": "linear16",
        "sampleRate": sample_rate,
    }


def _bypass_proxy_for_deepgram():
    deepgram_hosts = {"api.deepgram.com", ".deepgram.com"}
    for name in ("NO_PROXY", "no_proxy"):
        existing = [item.strip() for item in os.getenv(name, "").split(",") if item.strip()]
        merged = existing[:]
        for host in deepgram_hosts:
            if host not in merged:
                merged.append(host)
        os.environ[name] = ",".join(merged)


@sock.route("/api/interview/live-transcript")
def live_transcript_socket(ws):
    logger = current_app.logger
    _, session, auth_error = _authenticate_socket()
    if auth_error:
        logger.warning("Live transcript socket rejected: %s", auth_error)
        _send_json(ws, {"type": "error", "message": auth_error})
        return

    api_key = (os.getenv("DEEPGRAM_API_KEY") or "").strip()
    if not api_key or api_key.lower() in {"your_key_here", "replace_with_your_deepgram_api_key"}:
        logger.error("Live transcript socket rejected: DEEPGRAM_API_KEY is missing")
        _send_json(ws, {"type": "error", "message": "DEEPGRAM_API_KEY is missing. Add a valid key in backend/.env."})
        return

    outbound = queue.Queue()
    stop_event = threading.Event()

    def outbound_sender():
        while not stop_event.is_set():
            try:
                payload = outbound.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                _send_json(ws, payload)
            except Exception:
                stop_event.set()
                break

    sender_thread = threading.Thread(target=outbound_sender, daemon=True)
    sender_thread.start()

    _bypass_proxy_for_deepgram()
    deepgram = DeepgramClient(
        api_key,
        DeepgramClientOptions(
            verbose=logging.ERROR,
            options={"termination_exception_connect": "true"},
        ),
    )
    live_sample_rate = 16000
    endpointing_ms = 200
    keyword_list = build_deepgram_keywords(session)
    logger.info(
        "Live transcript socket connected. Starting Deepgram stream at %s Hz with %s keyword boosts.",
        live_sample_rate,
        len(keyword_list),
    )

    def on_open(_, open, **kwargs):
        logger.info("Deepgram live transcript stream is ready.")
        outbound.put(_ready_payload(live_sample_rate))

    def on_transcript(_, result, **kwargs):
        transcript = _extract_transcript(result)
        if not transcript:
            return
        outbound.put(
            {
                "type": "transcript",
                "transcript": transcript,
                "isFinal": bool(getattr(result, "is_final", False)),
                "speechFinal": bool(getattr(result, "speech_final", False)),
            }
        )

    def on_speech_started(_, speech_started, **kwargs):
        outbound.put({"type": "speech_started"})

    def on_utterance_end(_, utterance_end, **kwargs):
        outbound.put({"type": "utterance_end"})

    def on_error(_, error, **kwargs):
        message = f"Deepgram live STT error: {error}"
        logger.error(message)
        outbound.put({"type": "error", "message": message})

    def make_connection():
        live_connection = deepgram.listen.live.v("1")
        live_connection.on(LiveTranscriptionEvents.Open, on_open)
        live_connection.on(LiveTranscriptionEvents.Transcript, on_transcript)
        live_connection.on(LiveTranscriptionEvents.SpeechStarted, on_speech_started)
        live_connection.on(LiveTranscriptionEvents.UtteranceEnd, on_utterance_end)
        live_connection.on(LiveTranscriptionEvents.Error, on_error)
        return live_connection

    def make_options():
        return LiveOptions(
            model=os.getenv("DEEPGRAM_LIVE_MODEL", "nova-2"),
            language=os.getenv("DEEPGRAM_LANGUAGE", "en-US"),
            encoding="linear16",
            sample_rate=live_sample_rate,
            channels=1,
            smart_format=True,
            punctuate=True,
            interim_results=True,
            endpointing=str(endpointing_ms),
            vad_events=True,
            keywords=keyword_list or None,
        )

    connection = make_connection()
    try:
        started = connection.start(make_options())
    except Exception as exc:
        stop_event.set()
        message = f"Unable to start Deepgram live transcription: {type(exc).__name__}: {exc}"
        logger.error(message)
        _send_json(ws, {"type": "error", "message": message})
        return

    if not started:
        stop_event.set()
        message = "Unable to start Deepgram live transcription."
        logger.error(message)
        _send_json(ws, {"type": "error", "message": message})
        return

    outbound.put(_ready_payload(live_sample_rate))

    try:
        while not stop_event.is_set():
            message = ws.receive()
            if message is None:
                break

            if isinstance(message, str):
                try:
                    payload = json.loads(message)
                except json.JSONDecodeError:
                    continue
                if payload.get("type") in {"CloseStream", "stop"}:
                    break
                continue

            if isinstance(message, (bytes, bytearray)) and len(message) > 0:
                try:
                    connection.send(bytes(message))
                except Exception as exc:
                    message = f"Deepgram live stream rejected an audio chunk: {exc}"
                    logger.error(message)
                    outbound.put({"type": "error", "message": message})
                    break
    finally:
        stop_event.set()
        try:
            connection.finish()
        except Exception:
            pass
        logger.info("Live transcript socket closed.")
        sender_thread.join(timeout=1)
