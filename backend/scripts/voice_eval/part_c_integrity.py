"""Part C: audio integrity — do the words reach the backend unchanged?

C1 (transport): streams known PCM through the real live WebSocket with the
existing DEBUG_SAVE_ANSWER_AUDIO hook turned on, then reads back the exact
PCM the backend captured (backend/.debug-audio/<sessionId>/<answerId>.pcm)
and compares it byte-for-byte (SHA-256) against what was sent.

C2 (browser capture): drives the REAL frontend with Playwright + Chrome's
fake microphone, lets the page's own recording/websocket code run
untouched, and compares the backend-captured PCM against the original
file (resampled to 16 kHz) via cross-correlation + SNR of the residual,
since real capture is never bit-exact.

Needs the running backend started with DEBUG_SAVE_ANSWER_AUDIO=1 (see
run_all.py's preflight check) — no app code is changed for this; it's the
one debug hook the ground rules explicitly allow using.
"""

import asyncio
import hashlib
import time
from pathlib import Path

import numpy as np
import scipy.signal

import audio_io
from app_client import LIVE_SAMPLE_RATE, create_session, stream_live, submit_answer

DEBUG_AUDIO_DIR = Path(__file__).resolve().parents[2] / ".debug-audio"
POLL_TIMEOUT_S = 20
POLL_INTERVAL_S = 0.5


def _wait_for_debug_pcm(session_id, answer_id, timeout_s=POLL_TIMEOUT_S):
    path = DEBUG_AUDIO_DIR / str(session_id) / f"{answer_id}.pcm"
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if path.exists():
            # Background job writes the file then nothing else touches it;
            # a short settle avoids reading mid-write on a slow disk.
            time.sleep(0.2)
            return path.read_bytes()
        time.sleep(POLL_INTERVAL_S)
    return None


async def run_transport(token, session_id, question_id, utterances, log=print):
    """C1. `utterances`: list of {"path": Path, "text": str} (text unused,
    this part only cares about byte integrity, not transcription)."""
    rows = []
    tiny_wav = audio_io.float_to_wav_bytes(np.zeros(LIVE_SAMPLE_RATE // 2, dtype=np.float32))  # 0.5s silence, cheap filler

    for i, item in enumerate(utterances):
        arr = audio_io.read_wav_mono16k(item["path"])
        pcm_sent = audio_io.float_to_pcm16_bytes(arr)
        chunk_bytes = int(LIVE_SAMPLE_RATE * 2 * 0.1)
        chunks_sent = (len(pcm_sent) + chunk_bytes - 1) // chunk_bytes

        await stream_live(token, pcm_sent, session_id=session_id, finalize=False)

        try:
            answer = submit_answer(token, session_id, question_id, live_transcript="integrity probe", audio_bytes=tiny_wav)
        except Exception as error:
            rows.append({"part": "C1", "index": i, "match": False, "error": f"submit_answer failed: {error}"})
            continue

        pcm_received = _wait_for_debug_pcm(session_id, answer["answerId"])
        if pcm_received is None:
            rows.append({"part": "C1", "index": i, "match": False,
                         "error": "No debug .pcm file appeared — is DEBUG_SAVE_ANSWER_AUDIO really 1 on the running backend?"})
            continue

        sha_sent = hashlib.sha256(pcm_sent).hexdigest()
        sha_received = hashlib.sha256(pcm_received).hexdigest()
        rows.append({
            "part": "C1", "index": i, "match": sha_sent == sha_received,
            "bytes_sent": len(pcm_sent), "bytes_received": len(pcm_received),
            "chunks_sent": chunks_sent, "sha_sent": sha_sent, "sha_received": sha_received, "error": None,
        })
        log(f"[Part C1] utterance {i + 1}/{len(utterances)}: identical={sha_sent == sha_received}")

    return rows


def _best_alignment_snr(original, received):
    """Cross-correlate to find the best time alignment, then SNR of
    (aligned original - received) in dB. Returns (lag_samples, snr_db,
    duration_diff_s)."""
    n = min(len(original), len(received))
    if n == 0:
        return None, None, None
    correlation = scipy.signal.correlate(received, original, mode="full")
    lag = int(np.argmax(correlation) - (len(original) - 1))
    if lag >= 0:
        a = original[: len(received) - lag] if lag < len(received) else np.array([])
        b = received[lag: lag + len(a)]
    else:
        a = original[-lag: -lag + len(received)]
        b = received[: len(a)]
    m = min(len(a), len(b))
    a, b = a[:m], b[:m]
    if m == 0:
        return lag, None, (len(received) - len(original)) / LIVE_SAMPLE_RATE
    residual = a - b
    signal_power = np.mean(a.astype(np.float64) ** 2)
    noise_power = np.mean(residual.astype(np.float64) ** 2)
    snr_db = 10 * np.log10(signal_power / noise_power) if noise_power > 0 and signal_power > 0 else None
    return lag, snr_db, (len(received) - len(original)) / LIVE_SAMPLE_RATE


def run_browser_capture(base_url, token, session_id, question_id, utterances, log=print):
    """C2. Returns (rows, skip_reason). skip_reason is set (rows empty)
    when Playwright/the browser environment can't do this at all — never
    fabricated results."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as error:
        return [], f"Playwright not available: {error}"

    rows = []
    with sync_playwright() as p:
        for i, item in enumerate(utterances):
            wav_path = str(item["path"].resolve())
            # Chrome reads --use-file-for-fake-audio-capture once at launch,
            # so each utterance (a different source file) needs its own
            # browser process.
            try:
                browser = p.chromium.launch(args=[
                    "--use-fake-ui-for-media-stream",
                    "--use-fake-device-for-media-stream",
                    f"--use-file-for-fake-audio-capture={wav_path}",
                    "--autoplay-policy=no-user-gesture-required",
                ])
            except Exception as error:
                return rows, f"Chromium failed to launch: {error}"
            context = browser.new_context()
            page = context.new_page()
            answer_responses = []

            def _capture_answer_response(response, _store=answer_responses):
                if "/answer" in response.url and response.request.method == "POST":
                    try:
                        _store.append(response.json())
                    except Exception:
                        pass

            page.on("response", _capture_answer_response)
            try:
                page.goto(f"{base_url}/login", wait_until="domcontentloaded")
                page.evaluate(
                    "([tok, sid]) => { localStorage.setItem('token', tok); localStorage.setItem('prepPilot_token', tok); "
                    "sessionStorage.setItem('sessionId', sid); }",
                    [token, str(session_id)],
                )
                page.goto(f"{base_url}/interview/session", wait_until="domcontentloaded")
                mic_button = page.locator(".mic-button")
                mic_button.wait_for(state="visible", timeout=15000)
                page.wait_for_function(
                    "() => !document.querySelector('.mic-button')?.disabled", timeout=20000
                )
                if "mic-button--recording" not in (mic_button.get_attribute("class") or ""):
                    mic_button.click()
                original = audio_io.read_wav_mono16k(item["path"])
                duration_s = len(original) / audio_io.SR
                page.wait_for_timeout(int((duration_s + 1.5) * 1000))
                mic_button.click()  # stop -> triggers the real submit flow
                page.wait_for_timeout(4000)  # let the submit_answer request land and the response arrive

                if not answer_responses or not answer_responses[-1].get("answerId"):
                    rows.append({"part": "C2", "index": i, "status": "failed",
                                 "error": "Browser never submitted an answer (no /answer response captured) — "
                                          "mic auto-start, TTS autoplay, or the stop click likely didn't fire as expected."})
                    continue
                answer_id = answer_responses[-1]["answerId"]
                pcm_received_bytes = _wait_for_debug_pcm(session_id, answer_id)
                if pcm_received_bytes is None:
                    rows.append({"part": "C2", "index": i, "status": "failed",
                                 "error": "Browser submitted an answer but no debug .pcm appeared — "
                                          "is DEBUG_SAVE_ANSWER_AUDIO=1 on the running backend?"})
                    continue
                received = audio_io.pcm16_bytes_to_float(pcm_received_bytes)
                lag, snr_db, duration_diff_s = _best_alignment_snr(original, received)
                rows.append({
                    "part": "C2", "index": i, "status": "ok", "error": None,
                    "lag_samples": lag, "snr_db": snr_db, "duration_diff_s": duration_diff_s,
                    "original_duration_s": duration_s, "received_duration_s": len(received) / audio_io.SR,
                    "reference": item["text"], "hypothesis": answer_responses[-1].get("serverTranscript", ""),
                })
                log(f"[Part C2] utterance {i + 1}/{len(utterances)}: captured, SNR vs original = {snr_db}")
            except Exception as error:
                rows.append({"part": "C2", "index": i, "status": "failed", "error": f"{type(error).__name__}: {error}"})
                log(f"[Part C2] utterance {i + 1}/{len(utterances)}: FAILED — {error}")
            finally:
                context.close()
                browser.close()

    return rows, None


def preflight_debug_audio(token, session_id, question_id, timeout_s=10):
    """One cheap probe answer to confirm DEBUG_SAVE_ANSWER_AUDIO=1 is
    actually in effect on the RUNNING backend before spending a whole
    C1/C2 pass on something that will fail every single time otherwise."""
    tiny_wav = audio_io.float_to_wav_bytes(np.zeros(audio_io.SR // 4, dtype=np.float32))
    try:
        answer = submit_answer(token, session_id, question_id, live_transcript="preflight probe", audio_bytes=tiny_wav)
    except Exception as error:
        return False, f"preflight submit_answer failed: {error}"
    pcm = _wait_for_debug_pcm(session_id, answer["answerId"], timeout_s=timeout_s)
    if pcm is None:
        return False, ("No .pcm file appeared under backend/.debug-audio/ for a probe answer. Part C requires the "
                        "running backend to have been started with DEBUG_SAVE_ANSWER_AUDIO=1 — restart it with that "
                        "env var set and re-run. Skipping Part C.")
    return True, None


def run(part_c1_n=15, part_c2_n=5, base_url="http://localhost:3000", log=print, email=None, token=None, seed=42):
    import dataset_prep

    pool = dataset_prep.fetch_subset("clean", part_c1_n + part_c2_n, seed=seed + 7, extra_for_babble=0)
    c1_utts = pool[:part_c1_n]
    c2_utts = pool[part_c1_n: part_c1_n + part_c2_n]

    session_id, question_id = create_session(token, job_role="Software Engineer")
    log(f"[Part C] Using one reused throwaway session/question for all C1/C2 answers (session={session_id}).")

    ok, reason = preflight_debug_audio(token, session_id, question_id)
    if not ok:
        log(f"[Part C] SKIPPED: {reason}")
        return {"c1_rows": [], "c2_rows": [], "c2_skip_reason": reason, "preflight_failed_reason": reason,
                "session_id": str(session_id)}

    c1_rows = asyncio.run(run_transport(token, session_id, question_id, c1_utts, log=log))
    c2_rows, c2_skip_reason = run_browser_capture(base_url, token, session_id, question_id, c2_utts, log=log)

    return {"c1_rows": c1_rows, "c2_rows": c2_rows, "c2_skip_reason": c2_skip_reason, "session_id": str(session_id)}
