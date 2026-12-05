import asyncio
import json
import logging
import os
import queue
import threading

from fastapi import APIRouter, WebSocket
from starlette.websockets import WebSocketDisconnect

from ...shared.errors import NotFoundError, UnauthorizedError
from ..interview import service as interview_service
from ..user.dependencies import get_user_from_token
from . import pcm_store
from . import service as voice_service
from .live_tracker import LiveFeedbackTracker

logger = logging.getLogger("prepPilot.voice.websocket")
router = APIRouter()


def _authenticate(token, session_id):
    """Same checks as the old Flask `_authenticate_socket`, but routed through
    the proper module boundaries (`user`/`interview` service calls) instead of
    reaching into their collections directly, which the old code did."""
    if not token:
        return None, None, "Access denied. No token provided."
    try:
        user = get_user_from_token(token)
    except UnauthorizedError as error:
        return None, None, error.message

    session = None
    if session_id:
        try:
            session = interview_service.get_owned_session(session_id, user["_id"])
        except NotFoundError:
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


def _extract_live_words(result):
    """Same {word, start, end, confidence} shape stt_engine extracts from the
    batch API, pulled from Deepgram's live streaming result instead.
    `confidence` is carried through for the frontend to flag low-confidence
    words later — nothing here consumes it yet, scoring is unaffected."""
    try:
        alternatives = result.channel.alternatives if result.channel else []
        if not alternatives:
            return []
        words = getattr(alternatives[0], "words", None) or []
        return [
            {
                "word": getattr(w, "punctuated_word", None) or getattr(w, "word", ""),
                "start": getattr(w, "start", None),
                "end": getattr(w, "end", None),
                "confidence": getattr(w, "confidence", None),
            }
            for w in words
            if getattr(w, "start", None) is not None and getattr(w, "end", None) is not None
        ]
    except Exception:
        return []


def _ready_payload(sample_rate):
    return {"type": "ready", "encoding": "linear16", "sampleRate": sample_rate}


def drain_while_live(pending_queue, stop_event, send_fn, poll_s=0.2):
    """Keeps pulling from `pending_queue` and calling `send_fn(payload)`
    until both stop_event is set AND the queue is empty — not just until
    stop_event flips. connection.finish() (see the route's `finally` block)
    dispatches Deepgram's trailing final transcript via on_transcript
    *while this is still running*; exiting the instant stop_event flips
    (the old behaviour) could abandon that item in the queue, silently
    dropping the last words of an answer. Returns (sent_count, stopped_on_error).
    """
    sent = 0
    stopped_on_error = False
    while not (stop_event.is_set() and pending_queue.empty()):
        try:
            payload = pending_queue.get(timeout=poll_s)
        except queue.Empty:
            continue
        try:
            send_fn(payload)
            sent += 1
        except Exception:
            stop_event.set()
            stopped_on_error = True
            break
    return sent, stopped_on_error


class FinalizeCoordinator:
    """Bridges the synchronous, cross-thread Deepgram on_transcript callback
    with an async wait for "the trailing final has arrived" — so stopping an
    answer doesn't read the live transcript before Deepgram's last word for
    it has actually landed, without blocking forever if it never does (e.g.
    Deepgram never acks the Finalize request, or the connection drops).

    begin() right before asking Deepgram to finalize; observe() from
    on_transcript for every result (final or not); wait() (off the event
    loop, via asyncio.to_thread) blocks up to timeout_s for the first final
    observed after begin(), returning True if one arrived, False on timeout.
    """

    def __init__(self):
        self._event = threading.Event()
        self._pending = threading.Event()

    def begin(self):
        self._event.clear()
        self._pending.set()

    def observe(self, is_final, speech_final):
        if self._pending.is_set() and (is_final or speech_final):
            self._pending.clear()
            self._event.set()

    def wait(self, timeout_s):
        got_it = self._event.wait(timeout_s)
        self._pending.clear()
        return got_it


# Deepgram's own CloseStream teardown (connection.finish(), below) also
# finalizes trailing audio, but only as part of a slower full-connection
# close — the Finalize round trip above is the fast, bounded path for the
# common case. This is the budget for that fast path specifically, kept a
# little under the frontend's own hard cap (FINALIZE_WAIT_MS) so a slow
# Deepgram response still lets the frontend's cap, not this one, be what's
# hit in the worst case. The frontend only sends `finalize` at all when it
# knows there's genuinely unflushed interim text, so this is rarely even
# invoked — kept short regardless, since Deepgram's response to a Finalize
# it can actually act on typically lands well under 200ms.
FINALIZE_WAIT_BUDGET_S = 0.35


@router.websocket("/api/interview/live-transcript")
async def live_transcript_socket(websocket: WebSocket):
    await websocket.accept()
    loop = asyncio.get_running_loop()

    token = (websocket.query_params.get("token") or "").strip()
    session_id = websocket.query_params.get("sessionId") or websocket.query_params.get("session_id")
    _, session, auth_error = _authenticate(token, session_id)
    if auth_error:
        logger.warning("Live transcript socket rejected: %s", auth_error)
        await websocket.send_json({"type": "error", "message": auth_error})
        await websocket.close()
        return

    api_key = (os.getenv("DEEPGRAM_API_KEY") or "").strip()
    if not api_key or api_key.lower() in {"your_key_here", "replace_with_your_deepgram_api_key"}:
        logger.error("Live transcript socket rejected: DEEPGRAM_API_KEY is missing")
        await websocket.send_json({"type": "error", "message": "DEEPGRAM_API_KEY is missing. Add a valid key in backend/.env."})
        await websocket.close()
        return

    outbound: "queue.Queue" = queue.Queue()
    stop_event = threading.Event()

    def send_from_any_thread(payload):
        """
        The Deepgram SDK's live client fires its on_* callbacks from its own
        background thread, not from this coroutine's event loop thread. A
        Starlette WebSocket.send_* is a coroutine that must run on the loop,
        so callback threads hand payloads to this instead of calling send()
        directly (that would be a cross-thread asyncio violation). The old
        Flask version didn't need this bridge because flask-sock's `ws.send()`
        is plain synchronous IO, safe to call from any thread.
        """
        outbound.put(payload)

    def _send_sync(payload):
        future = asyncio.run_coroutine_threadsafe(websocket.send_json(payload), loop)
        future.result(timeout=5)

    def outbound_sender():
        drain_while_live(outbound, stop_event, _send_sync)

    sender_thread = threading.Thread(target=outbound_sender, daemon=True)
    sender_thread.start()

    from ...shared.network import bypass_proxy_for_deepgram

    bypass_proxy_for_deepgram()
    from deepgram import DeepgramClient, DeepgramClientOptions, LiveOptions, LiveTranscriptionEvents

    deepgram = DeepgramClient(
        api_key,
        DeepgramClientOptions(
            verbose=logging.ERROR,
            options={"termination_exception_connect": "true"},
        ),
    )
    live_sample_rate = 16000
    # Lower than Deepgram's/our own earlier default of 200 — the lower this
    # is, the sooner a phrase commits to a stable "final" (and stops being
    # revisable interim text) once you pause, even briefly, between clauses.
    # 200 wasn't low enough for continuous speech with only short pauses to
    # ever lock in, so the interim span (and visible revisions within it)
    # could stay open far longer than intended.
    try:
        endpointing_ms = int(os.getenv("DEEPGRAM_ENDPOINTING_MS", "100"))
    except (TypeError, ValueError):
        endpointing_ms = 100
    finalize_coordinator = FinalizeCoordinator()

    # Track 1 (pace/pause/filler/tone nudges) only runs — and only ever emits
    # to the client — in tutor mode. Mock mode skips it entirely rather than
    # running it in the background and discarding the output.
    is_tutor_mode = (session or {}).get("mode") == "tutor"
    live_feedback_tracker = LiveFeedbackTracker() if is_tutor_mode else None

    # Track 2 (batch analysis, both modes) now reuses this same raw PCM
    # instead of separately decoding the recorded webm answer — no ffmpeg
    # dependency needed. Flushed once in the `finally` block below so
    # interview.service can pick it up from a later, separate HTTP request.
    pcm_buffer = bytearray()

    keyword_list = voice_service.build_keywords(
        job_role=(session or {}).get("jobRole", ""),
        job_description=(session or {}).get("jobDescription", ""),
        resume_summary=(session or {}).get("resumeSummary", ""),
        job_keywords=(session or {}).get("jobKeywords", ""),
    )
    logger.info(
        "Live transcript socket connected. Starting Deepgram stream at %s Hz with %s keyword boosts.",
        live_sample_rate,
        len(keyword_list),
    )

    def on_open(_, open, **kwargs):
        logger.info("Deepgram live transcript stream is ready.")
        send_from_any_thread(_ready_payload(live_sample_rate))

    def on_transcript(_, result, **kwargs):
        transcript = _extract_transcript(result)
        is_final = bool(getattr(result, "is_final", False))
        speech_final = bool(getattr(result, "speech_final", False))
        # Must run even for an empty/no-speech result — a pending finalize
        # request should still complete on trailing silence, not hang the
        # caller's wait() until its own timeout every time.
        finalize_coordinator.observe(is_final, speech_final)
        if not transcript:
            return
        send_from_any_thread(
            {
                "type": "transcript",
                "transcript": transcript,
                "isFinal": is_final,
                "speechFinal": speech_final,
            }
        )
        # Pace/pause/filler timing is only meaningful on final segments —
        # interim results get revised and their word timings shift around.
        if live_feedback_tracker is not None and (is_final or speech_final):
            words = _extract_live_words(result)
            for event in live_feedback_tracker.on_transcript_result(words):
                send_from_any_thread(event)

    def on_speech_started(_, speech_started, **kwargs):
        send_from_any_thread({"type": "speech_started"})

    def on_utterance_end(_, utterance_end, **kwargs):
        send_from_any_thread({"type": "utterance_end"})

    def on_error(_, error, **kwargs):
        message = f"Deepgram live STT error: {error}"
        logger.error(message)
        send_from_any_thread({"type": "error", "message": message})

    def make_connection():
        live_connection = deepgram.listen.live.v("1")
        live_connection.on(LiveTranscriptionEvents.Open, on_open)
        live_connection.on(LiveTranscriptionEvents.Transcript, on_transcript)
        live_connection.on(LiveTranscriptionEvents.SpeechStarted, on_speech_started)
        live_connection.on(LiveTranscriptionEvents.UtteranceEnd, on_utterance_end)
        live_connection.on(LiveTranscriptionEvents.Error, on_error)
        return live_connection

    def make_options():
        model = os.getenv("DEEPGRAM_LIVE_MODEL", "nova-2")
        # Deepgram's nova-3 doesn't support the legacy `keywords` boost param
        # at all (it needs `keyterm` instead, which this SDK version's
        # LiveOptions has no field for) — sending `keywords` with nova-3
        # makes Deepgram reject the whole WebSocket handshake with HTTP 400,
        # silently killing live transcription entirely (falls back to slow
        # periodic re-transcription). Drop the boost there rather than break
        # the connection; add keyterm support if nova-3 boosting is needed.
        supports_keywords = not model.startswith("nova-3")
        return LiveOptions(
            model=model,
            language=os.getenv("DEEPGRAM_LANGUAGE", "en-US"),
            encoding="linear16",
            sample_rate=live_sample_rate,
            channels=1,
            smart_format=True,
            punctuate=True,
            interim_results=True,
            endpointing=str(endpointing_ms),
            vad_events=True,
            keywords=(keyword_list or None) if supports_keywords else None,
            # Without this, Deepgram strips disfluencies ("um", "uh", ...)
            # out of the transcript entirely before we ever see them — the
            # filler-word nudge in live_tracker.py was matching against
            # words Deepgram had already silently removed.
            filler_words=True,
        )

    connection = make_connection()
    try:
        started = await asyncio.to_thread(connection.start, make_options())
    except Exception as exc:
        stop_event.set()
        message = f"Unable to start Deepgram live transcription: {type(exc).__name__}: {exc}"
        logger.error(message)
        await websocket.send_json({"type": "error", "message": message})
        await websocket.close()
        return

    if not started:
        stop_event.set()
        message = "Unable to start Deepgram live transcription."
        logger.error(message)
        await websocket.send_json({"type": "error", "message": message})
        await websocket.close()
        return

    await websocket.send_json(_ready_payload(live_sample_rate))

    try:
        while not stop_event.is_set():
            try:
                message = await websocket.receive()
            except WebSocketDisconnect:
                break

            if message.get("type") == "websocket.disconnect":
                break

            text = message.get("text")
            if text is not None:
                try:
                    payload = json.loads(text)
                except json.JSONDecodeError:
                    continue
                msg_type = payload.get("type")
                if msg_type in {"CloseStream", "stop"}:
                    break
                if msg_type == "finalize":
                    # Fast, bounded path for "flush the trailing words before
                    # I read the transcript" — asks Deepgram to finalize
                    # whatever audio it has buffered right now, without
                    # tearing down the connection (that's CloseStream,
                    # below, and is slower). Blocks this loop for up to
                    # FINALIZE_WAIT_BUDGET_S, which is fine: the frontend has
                    # already stopped sending audio by the time it asks for this.
                    finalize_coordinator.begin()
                    try:
                        await asyncio.to_thread(connection.send, json.dumps({"type": "Finalize"}))
                    except Exception as exc:
                        logger.error("Failed to forward Finalize to Deepgram: %s", exc)
                    got_final = await asyncio.to_thread(finalize_coordinator.wait, FINALIZE_WAIT_BUDGET_S)
                    send_from_any_thread({"type": "finalized", "timedOut": not got_final})
                continue

            data = message.get("bytes")
            if data:
                pcm_buffer.extend(data)
                if live_feedback_tracker is not None:
                    # aubio's per-hop pitch/RMS math on a ~32ms chunk is cheap
                    # enough to run inline on the event loop; no to_thread
                    # needed here unlike the Deepgram SDK call below.
                    for event in live_feedback_tracker.on_audio_chunk(bytes(data)):
                        send_from_any_thread(event)
                try:
                    # connection.send() is the (synchronous) Deepgram SDK call —
                    # run it off the event loop thread so one slow/blocking
                    # send can't stall every other concurrent connection this
                    # single-process FastAPI server is handling.
                    await asyncio.to_thread(connection.send, bytes(data))
                except Exception as exc:
                    error_message = f"Deepgram live stream rejected an audio chunk: {exc}"
                    logger.error(error_message)
                    send_from_any_thread({"type": "error", "message": error_message})
                    break
    finally:
        # Flush whatever PCM was captured *before* the slow Deepgram
        # teardown below — the client (frontend or a test script) closes
        # its side of the WebSocket and immediately POSTs the answer, and
        # connection.finish() alone can take several seconds to complete
        # server-side. Flushing after it would lose that race and
        # interview.service would find nothing buffered yet. Even a partial
        # buffer from a disconnect mid-answer is better signal for Track 2
        # than nothing, so this runs on every exit path, not just a clean
        # close.
        if session_id and pcm_buffer:
            pcm_store.store_pcm(session_id, bytes(pcm_buffer))
        try:
            await asyncio.to_thread(connection.finish)
        except Exception:
            pass
        # Only now: connection.finish() sends Deepgram its own CloseStream
        # and blocks until Deepgram's trailing results (if any weren't
        # already flushed by a `finalize` request above) have been
        # dispatched via on_transcript — which queues them into `outbound`.
        # Setting stop_event any earlier than this risked the sender thread
        # exiting before those were ever queued; its loop condition (above)
        # additionally keeps it alive until the queue is actually empty, so
        # whatever got queued during finish() above still goes out.
        stop_event.set()
        logger.info("Live transcript socket closed.")
        # Off the event loop: a blocking join here froze every other request
        # (including the answer submit that follows this close) for up to 1 s.
        await asyncio.to_thread(sender_thread.join, 1)
        try:
            await websocket.close()
        except Exception:
            pass
