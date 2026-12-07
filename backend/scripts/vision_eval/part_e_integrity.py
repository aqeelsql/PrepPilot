"""Part E: integrity — does the summary JSON the real frontend sends match
what the real backend ends up storing? Drives the REAL frontend (Chrome's
fake camera, a real synthetic test video) through a REAL interview
session against the REAL local backend. No app code is changed.

Correction to the original spec: the vision summary is NOT sent over a
WebSocket — it's a plain HTTP POST to
`/api/interview/{session_id}/vision-summary` (see
backend/app/modules/vision/models.py). Captured here via Playwright's
request interception instead of WebSocket frame events — same idea,
different transport, confirmed by reading the real router/service code
in Step 0 rather than assumed.

There's also no raw per-window database row to diff against (vision data
is an in-memory accumulator — see vision/repository.py's own docstring on
why). What IS persisted is the final per-session aggregate
(eyeContactScore/postureScore/emotionDistribution/nervousnessScore/
nervousnessSubscores) written once `end_interview` runs. So the
field-by-field comparison here is: independently recompute that same
aggregate from every captured POST body (using the exact formula copied
from vision/service.py's get_session_aggregate(), cited inline) and
compare it against what the backend itself persisted. If the backend's
aggregation pipeline is correct, these must match exactly — this still
tests real integrity end to end, just at the level that's actually
durable.
"""

import json
import secrets
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

import app_client
import config
import dataset_prep

VIDEO_DIR = Path(__file__).resolve().parent / "data" / "test_videos"
WATCH_SECONDS = 28  # page load + model init eats several seconds before _sample() ever
# starts — confirmed directly that 16s wasn't enough margin (0 messages) but 20s was
# (2 messages); 28s leaves real headroom for >=2 full SUMMARY_WINDOW_MS (7s) flushes
EXPRESSIONS = ("neutral", "confident", "nervous", "stressed")
NERVOUSNESS_SUBSCORES = ("blink_rate", "brow_tension", "gaze_aversion")


def _ffmpeg_path():
    import shutil

    found = shutil.which("ffmpeg")
    if found:
        return found
    # Known install location on this machine (see README) — not hardcoded
    # blindly, just a documented fallback if PATH doesn't have it.
    fallback = Path(r"C:\Users\rajaa\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0-full_build\bin\ffmpeg.exe")
    return str(fallback) if fallback.exists() else None


def make_test_videos(log=print):
    """3 short looping videos built from real labelled still images (one
    smiling, one not smiling, one eyes-closed) — not real webcam footage,
    clearly stated. They only need to drive Chrome's fake camera for the
    integrity check (does the pipeline move bytes correctly?), not to
    re-validate classification accuracy (that's Part A)."""
    ffmpeg = _ffmpeg_path()
    if not ffmpeg:
        return None, "ffmpeg not found on PATH or at the known fallback location"

    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    smile_meta = dataset_prep.fetch_smile_subset(100)  # reuses Part A's cache
    eyes_meta = dataset_prep.fetch_eyes_closed_subset(100)
    sources = [smile_meta[0]["path"], smile_meta[100]["path"], eyes_meta[0]["path"]]
    videos = []
    for i, src in enumerate(sources):
        # Chrome's --use-file-for-fake-video-capture needs Y4M (confirmed
        # directly: an H.264 .mp4 made getUserMedia reject with
        # NotFoundError "Requested device not found" every time, even
        # though the same flags/file path pattern work fine for the fake
        # *audio* device in the voice evaluation's equivalent test).
        out = VIDEO_DIR / f"test_{i}.y4m"
        if not out.exists():
            subprocess.run(
                [ffmpeg, "-y", "-loop", "1", "-i", str(src), "-t", str(WATCH_SECONDS + 2),
                 "-vf", "scale=640:480", "-r", "15", "-pix_fmt", "yuv420p", str(out)],
                check=True, capture_output=True,
            )
        videos.append(out)
    return videos, None


def _recompute_aggregate(windows):
    """Exact copy of vision/service.py's get_session_aggregate() math,
    applied to the windows WE captured being sent — see module docstring
    for why this is the honest version of "field by field" available."""
    if not windows:
        return None
    window_count = len(windows)
    eye_contact_sum = sum(w["eye_contact_ratio"] for w in windows)
    nervousness_sum = sum(w["nervousness_score"] for w in windows)
    posture_flag_total = sum(w.get("posture_flag_count", 0) for w in windows)
    subscore_sums = {name: sum((w.get("nervousness_subscores") or {}).get(name, 0) for w in windows) for name in NERVOUSNESS_SUBSCORES}
    expression_counts = {e: sum((w.get("expression_distribution") or {}).get(e, 0) for w in windows) for e in EXPRESSIONS}
    expression_total = sum(expression_counts.values()) or 1.0

    return {
        "eyeContactScore": round((eye_contact_sum / window_count) * 100),
        "postureScore": max(0, 100 - posture_flag_total * 4),  # POSTURE_PENALTY_PER_FLAG=4, MIN_POSTURE_SCORE=0
        "emotionDistribution": {e: round((expression_counts[e] / expression_total) * 100) for e in EXPRESSIONS},
        "nervousnessScore": round((nervousness_sum / window_count) * 100),
        "nervousnessSubscores": {name: round((subscore_sums[name] / window_count) * 100) for name in NERVOUSNESS_SUBSCORES},
        "windowCount": window_count,
    }


def _largest_numeric_diff(expected, actual, path=""):
    worst = 0.0
    worst_path = None
    if expected is None or actual is None:
        return 0.0, None
    for key in expected:
        ep, ap = expected.get(key), actual.get(key) if isinstance(actual, dict) else None
        full_path = f"{path}.{key}" if path else key
        if isinstance(ep, dict):
            diff, p = _largest_numeric_diff(ep, ap, full_path)
            if diff > worst:
                worst, worst_path = diff, p
        elif isinstance(ep, (int, float)) and isinstance(ap, (int, float)):
            diff = abs(ep - ap)
            if diff > worst:
                worst, worst_path = diff, full_path
    return worst, worst_path


def run(log=print):
    videos, skip_reason = make_test_videos(log=log)
    if not videos:
        return {"skipped": True, "reason": skip_reason}

    email = f"vision-eval-{secrets.token_hex(4)}@example.com"
    token = app_client.register_and_verify(email, "VisionEval!2026", "Vision Eval Test User")
    results = []
    try:
        for i, video_path in enumerate(videos):
            log(f"[Part E] Test video {i + 1}/{len(videos)} ({video_path.name})...")
            session_id, _question_id = app_client.create_session(token, job_role="Software Engineer")

            sent_windows = []

            def on_request(request, _store=sent_windows):
                if "/vision-summary" in request.url and request.method == "POST":
                    try:
                        # post_data is a property in this Playwright version,
                        # not a method — calling it as post_data() raised
                        # TypeError on every single request, silently
                        # swallowed here, which is why every run up to now
                        # reported 0 messages despite the real frontend
                        # sending them correctly the whole time.
                        _store.append(json.loads(request.post_data))
                    except Exception as error:
                        print(f"[Part E] WARNING: failed to parse a vision-summary request body: {error}")

            with sync_playwright() as p:
                browser = p.chromium.launch(args=[
                    "--use-fake-ui-for-media-stream",
                    "--use-fake-device-for-media-stream",
                    f"--use-file-for-fake-video-capture={video_path.resolve()}",
                ])
                context = browser.new_context()
                page = context.new_page()
                page.on("request", on_request)
                try:
                    page.goto(f"{config.FRONTEND_URL}/login", wait_until="domcontentloaded")
                    page.evaluate(
                        "([tok, sid]) => { localStorage.setItem('token', tok); localStorage.setItem('prepPilot_token', tok); "
                        "sessionStorage.setItem('sessionId', sid); }",
                        [token, str(session_id)],
                    )
                    page.goto(f"{config.FRONTEND_URL}/interview/session", wait_until="domcontentloaded")
                    page.wait_for_timeout(WATCH_SECONDS * 1000)
                finally:
                    context.close()
                    browser.close()

            app_client.end_interview(token, session_id)
            time.sleep(1)  # let the end-of-interview write land
            stored = app_client.get_session_vision_fields(session_id)
            expected = _recompute_aggregate(sent_windows)
            diff, diff_path = _largest_numeric_diff(expected, stored) if expected and stored else (None, None)
            results.append({
                "video": video_path.name, "session_id": str(session_id),
                "messages_sent": len(sent_windows), "stored": stored, "expected_from_sent": expected,
                "largest_diff": diff, "largest_diff_field": diff_path,
            })
            log(f"[Part E]   {len(sent_windows)} vision-summary messages sent; largest field diff vs stored = {diff}")
    finally:
        try:
            app_client.delete_account(token)
        except Exception as error:
            log(f"[Part E] WARNING: could not delete test user: {error}")

    return {"skipped": False, "results": results}
