"""Part E: round-trip intelligibility of the AI voice. Reuses real,
already-stored interview questions (read-only query against the local dev
DB — zero new question-generation LLM calls), synthesizes each with the
app's real TTS function, transcribes the audio back with the app's real
batch STT function (same vendor family — this is an automated
intelligibility check, not a human listening test, and the summary must
say so), and scores WER against the original question text.
"""

import base64
import time

from pymongo import MongoClient

from probe_client import AppProbe

MONGO_URI = "mongodb://localhost:27017/prepPilot"
ROLES = ["Software Engineer", "Frontend Developer", "Backend Developer", "Data Analyst", "Product Manager"]


def _pick_questions(per_role, seed):
    db = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000).get_default_database()
    picked = []
    for role in ROLES:
        pipeline = [
            {"$lookup": {"from": "interviewsessions", "localField": "sessionId", "foreignField": "_id", "as": "sess"}},
            {"$unwind": "$sess"},
            {"$match": {"sess.jobRole": role, "questionText": {"$ne": None, "$ne": ""}}},
            {"$sample": {"size": per_role}},  # MongoDB's own seeded-less random sample; fixed count, not fixed draw —
            # acceptable here since these are real pre-existing questions being *reused*, not a statistical test
            # sample whose exact membership needs to be reproducible run-to-run, only its size and role balance.
            {"$project": {"questionText": 1, "_id": 0}},
        ]
        for row in db.questions.aggregate(pipeline):
            picked.append({"role": role, "text": row["questionText"]})
    return picked


def run(per_role=5, seed=42, log=print):
    questions = _pick_questions(per_role, seed)
    log(f"[Part E] Reusing {len(questions)} real stored questions across {len(ROLES)} roles (no new question-gen calls).")

    probe = AppProbe()
    config = probe.call(op="config")
    rows = []
    try:
        for item in questions:
            text = item["text"]
            t0 = time.monotonic()
            tts_resp = probe.call(op="tts", text=text)
            synth_s = time.monotonic() - t0
            if not tts_resp.get("ok"):
                rows.append({"role": item["role"], "reference": text, "hypothesis": "", "synth_s": None, "error": tts_resp.get("error")})
                continue
            audio_bytes = base64.b64decode(tts_resp["audio_b64"])
            audio_b64 = base64.b64encode(audio_bytes).decode()
            t1 = time.monotonic()
            stt_resp = probe.call(op="stt", audio_b64=audio_b64, mimetype="audio/wav")
            stt_s = time.monotonic() - t1
            hyp = stt_resp.get("transcript", "") if stt_resp.get("ok") else ""
            rows.append({
                "part": "E", "condition": "tts_roundtrip", "noise": None, "snr": None, "role": item["role"],
                "reference": text, "hypothesis": hyp, "latency_s": stt_s, "synth_s": synth_s,
                "error": None if stt_resp.get("ok") else stt_resp.get("error"),
            })
    finally:
        probe.close()

    return {"rows": rows, "tts_model": config.get("ttsModel"), "stt_model": config.get("sttModel")}
