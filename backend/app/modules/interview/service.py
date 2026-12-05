import functools
import json
import os
import time
from datetime import timezone

from ...shared import debug_audio
from ...shared import scoring
from ...shared import scoring_constants as K
from ...shared.errors import BadRequestError, NotFoundError, ServiceUnavailableError, SpeechServiceError, UnprocessableEntityError
from ...shared.utils import iso_date, now_utc, object_id
from ..question_gen import adaptive
from ..question_gen import service as question_gen_service
from ..vision import service as vision_service
from .repository import AnswerRepository, InterviewSessionRepository, QuestionRepository

TOTAL_INTERVIEW_QUESTIONS = 8
START_DIFFICULTIES = ("easy", "medium", "hard")


def _context_label(job_description="", resume_summary=""):
    return question_gen_service.context_used(job_description, resume_summary)


def _question_payload(question):
    return {
        "questionId": str(question["_id"]),
        "questionText": question.get("questionText"),
        "order": question.get("order"),
        # Pre-rendered by adaptive.wording() from the stored trace — never
        # recomputed here or in the frontend. None for a question stored
        # before this field existed.
        "adaptiveNote": adaptive.wording(question.get("adaptiveTrace"), question.get("difficultyCheck")),
    }


def _voice_keywords_for_session(session):
    """
    Cross-module boundary fix vs. the old Flask code: `voice` no longer
    receives the raw session document (another module's collection) — just
    the plain fields it needs to build keyword boosts.
    """
    from ..voice import service as voice_service

    return voice_service.build_keywords(
        job_role=session.get("jobRole", ""),
        job_description=session.get("jobDescription", ""),
        resume_summary=session.get("resumeSummary", ""),
        job_keywords=session.get("jobKeywords", ""),
    )


def get_owned_session(session_id, user_id):
    session = InterviewSessionRepository.find_owned(session_id, user_id)
    if not session:
        raise NotFoundError("Interview session not found.")
    return session


def _persist_session_questions(session_id):
    questions = QuestionRepository.find_for_session(session_id)
    InterviewSessionRepository.collection().update_one(
        {"_id": session_id},
        {"$set": {"questions": [question["_id"] for question in questions], "updatedAt": now_utc()}},
    )
    return questions


def _poll_pending_score(answer_id, wait_s):
    """Wait up to wait_s (polling every 0.2s) for one pending evaluation to
    resolve. Returns its Content score if it lands as "ok" in time, else None
    — the caller then proceeds without it, never waiting longer. Never
    raises: any repository error is treated the same as "didn't resolve"."""
    deadline = time.monotonic() + wait_s
    try:
        while True:
            answer = AnswerRepository.find_by_id(answer_id)
            status = (answer.get("evaluation") or {}).get("status") if answer else None
            if status != "pending":
                return answer.get("score") if status == "ok" else None
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.2)
    except Exception as error:
        print(f"[Interview Service] Adaptive wait failed: {type(error).__name__}: {error}")
        return None


def _adaptive_plan(session, previous_question_texts):
    """(adaptive_context, band, trace) for the next question. Always runs —
    there is no on/off/shadow switch. Fail-open: any exception here returns
    (None, None, trace) with trace["applied"]=False and a reason, which
    leaves generation exactly as it was before adaptive difficulty existed
    — see question_gen/adaptive.py."""
    is_first_question = not previous_question_texts
    start_difficulty = session.get("startDifficulty") or adaptive.DEFAULT_START_DIFFICULTY
    try:
        answers = _answers_in_order(session["_id"])
        wait_timed_out = False
        if answers:
            last = answers[-1]
            if (last.get("evaluation") or {}).get("status") == "pending":
                started = time.monotonic()
                resolved_score = _poll_pending_score(last["_id"], adaptive.wait_seconds())
                print(f"[Interview Service] Adaptive: waited {round((time.monotonic() - started) * 1000)}ms for pending evaluation")
                if resolved_score is not None:
                    last = {**last, "score": resolved_score, "evaluation": {**(last.get("evaluation") or {}), "status": "ok"}}
                    answers = answers[:-1] + [last]
                else:
                    wait_timed_out = True

        valid_scores = [answer.get("score") for answer in answers if (answer.get("evaluation") or {}).get("status") == "ok"]
        skipped_unevaluated = len(answers) - len(valid_scores)
        window = adaptive.window_size()
        considered = valid_scores[-window:]
        average = sum(considered) / len(considered) if considered else None

        band = adaptive.performance_band(valid_scores, low=adaptive.low_threshold(), high=adaptive.high_threshold(), window=window)
        if band is None:
            band = adaptive.start_difficulty_band(start_difficulty)

        last_answer_text = answers[-1].get("answerText") if answers else None
        last_question_text = previous_question_texts[-1] if previous_question_texts else None
        context = adaptive.build_adaptive_context(band, last_question=last_question_text, last_answer_summary=last_answer_text)

        trace = {
            "scores_considered": considered,
            "skipped_unevaluated": skipped_unevaluated,
            "average": round(average, 1) if average is not None else None,
            "band": band,
            "instruction": context,
            "wait_timed_out": wait_timed_out,
            "applied": True,
            "reason": None,
            "is_first_question": is_first_question,
            "start_difficulty": start_difficulty,
        }
        return context, band, trace
    except Exception as error:
        print(f"[Interview Service] Adaptive planning failed, using unmodified prompt: {type(error).__name__}: {error}")
        trace = {
            "scores_considered": [], "skipped_unevaluated": None, "average": None, "band": None,
            "instruction": None, "wait_timed_out": False, "applied": False,
            "reason": f"{type(error).__name__}: {error}", "is_first_question": is_first_question,
            "start_difficulty": start_difficulty,
        }
        return None, None, trace


def _ensure_questions(session, minimum=1):
    questions = QuestionRepository.find_for_session(session["_id"])
    if len(questions) >= minimum or len(questions) >= TOTAL_INTERVIEW_QUESTIONS:
        return questions

    job_keywords = session.get("jobKeywords", "")
    if not job_keywords and (session.get("jobDescription") or session.get("resumeSummary")):
        try:
            job_keywords = question_gen_service.extract_context_keywords(
                session.get("jobRole", "General"),
                session.get("jobDescription", ""),
                session.get("resumeSummary", ""),
            )
            InterviewSessionRepository.collection().update_one(
                {"_id": session["_id"]},
                {"$set": {"jobKeywords": job_keywords, "updatedAt": now_utc()}},
            )
            session["jobKeywords"] = job_keywords
        except Exception as kw_error:
            print(f"[Interview Service] Keyword extraction error: {type(kw_error).__name__}: {kw_error}")

    try:
        while len(questions) < minimum and len(questions) < TOTAL_INTERVIEW_QUESTIONS:
            previous = [question.get("questionText", "") for question in questions]
            # Computed once per question, from answers already in the DB —
            # no extra LLM call, and bounded by adaptive.wait_seconds() at
            # worst (see question_gen/adaptive.py).
            adaptive_context, adaptive_band, adaptive_trace = _adaptive_plan(session, previous)
            # Judged against role / JD / resume, and (for a low/high band)
            # against the requested difficulty too, before it is stored (see
            # question_gen/judge.py); always returns a question.
            trace_out = {}
            generated = question_gen_service.generate_checked_question(
                session.get("jobRole", "General"),
                session.get("jobDescription", ""),
                previous,
                session.get("resumeSummary", ""),
                job_keywords,
                session_id=session["_id"],
                question_index=len(previous) + 1,
                adaptive_context=adaptive_context,
                requested_band=adaptive_band,
                trace_out=trace_out,
            )
            if generated in previous:
                print("[Interview Service] Duplicate question skipped, retrying...")
                break
            QuestionRepository.create_many(session["_id"], [generated])
            questions = _persist_session_questions(session["_id"])
            difficulty_check = trace_out.get("difficulty_check")
            QuestionRepository.update_by_id(
                questions[-1]["_id"],
                {"adaptiveBand": adaptive_band, "adaptiveTrace": adaptive_trace, "difficultyCheck": difficulty_check},
            )
            questions[-1]["adaptiveBand"] = adaptive_band
            questions[-1]["adaptiveTrace"] = adaptive_trace
            questions[-1]["difficultyCheck"] = difficulty_check
    except Exception as error:
        print(f"[Interview Service] Question generation error: {type(error).__name__}: {error}")
    return questions


def _build_resume_context(file_bytes, filename, job_role, existing_resume):
    if file_bytes:
        if not filename.lower().endswith((".pdf", ".docx")):
            raise BadRequestError("Only PDF or DOCX resumes are supported.")
        if len(file_bytes) > 10 * 1024 * 1024:
            raise BadRequestError("Resume must be 10MB or smaller.")
        parsed = question_gen_service.parse_and_summarize_resume(file_bytes, filename, job_role)
        if not parsed.get("isResume"):
            raise BadRequestError(
                "That file doesn't look like a resume or CV. Please upload your actual resume (PDF or DOCX)."
            )
        return {
            "resumeRef": {"fileName": filename, "fileSize": len(file_bytes), "uploadedAt": now_utc()},
            "resumeSummary": parsed["resumeSummary"],
            "resumeTextCharacters": parsed["charactersExtracted"],
        }

    resume = existing_resume or {}
    if resume.get("isActive"):
        return {
            "resumeRef": {
                "fileName": resume.get("fileName"),
                "fileSize": resume.get("fileSize"),
                "uploadedAt": resume.get("uploadedAt"),
            },
            "resumeSummary": resume.get("summary", ""),
            "resumeTextCharacters": resume.get("charactersExtracted", 0),
        }

    return {"resumeRef": None, "resumeSummary": "", "resumeTextCharacters": 0}


def _normalized_start_difficulty(start_difficulty):
    """"" / None -> default Medium; anything else must be one of
    START_DIFFICULTIES (existing validation-error format, like
    is_valid_job_role)."""
    cleaned = (start_difficulty or "").strip().lower()
    if not cleaned:
        return adaptive.DEFAULT_START_DIFFICULTY
    if cleaned not in START_DIFFICULTIES:
        raise BadRequestError("Start difficulty must be easy, medium or hard.")
    return cleaned


def _create_session(user_id, job_role, job_description="", file_bytes=None, filename=None, existing_resume=None, status="setup", start_difficulty=None):
    resume_context = _build_resume_context(file_bytes, filename or "resume", job_role, existing_resume)

    if not question_gen_service.is_valid_job_role(job_role):
        raise BadRequestError("Enter a valid job role.")

    session = InterviewSessionRepository.create(
        {
            "userId": user_id,
            "jobRole": job_role,
            "jobDescription": job_description,
            "jobKeywords": "",
            "status": status,
            "resumeRef": resume_context["resumeRef"],
            "resumeSummary": resume_context["resumeSummary"],
            "resumeTextCharacters": resume_context["resumeTextCharacters"],
            "contextUsed": _context_label(job_description, resume_context["resumeSummary"]),
            "startDifficulty": _normalized_start_difficulty(start_difficulty),
        }
    )
    return session, resume_context


def _vision_updates(session_id):
    """Session-document fields for the vision scores, shared by
    _record_answer and end_interview. Real client-side MediaPipe
    measurements when the browser sent any vision_summary windows; null with
    visionTracked = false when it didn't (camera declined, no face ever
    detected) — a missing measurement stays missing, never a placeholder."""
    aggregate = vision_service.get_session_aggregate(session_id)
    if aggregate is None:
        return {
            "eyeContactScore": None,
            "postureScore": None,
            "nervousnessScore": None,
            "nervousnessSubscores": None,
            "visionTracked": False,
        }
    return {
        "eyeContactScore": aggregate["eyeContactScore"],
        "postureScore": aggregate["postureScore"],
        "nervousnessScore": aggregate["nervousnessScore"],
        "nervousnessSubscores": aggregate["nervousnessSubscores"],
        "emotionDistribution": aggregate["emotionDistribution"],
        "visionTracked": True,
    }


def _vision_field(session, field):
    """Old sessions stored random eye-contact/posture numbers with
    visionTracked = false — those were never measurements, so report them
    as unavailable rather than echoing the stored value."""
    return session.get(field) if session.get("visionTracked") else None


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _measure_answer(answer_text, words, pcm, timing, stt_failed, vision=None):
    """Raw measurements for one answer -> (AnswerInputs, display metrics).
    Transcript metrics work from Deepgram timestamps, or from plain text +
    the client-measured duration when there are no timestamps; only the
    audio-derived ones (vocal variety, loudness) need the raw PCM. `vision`
    is the validated per-answer camera summary (None = no camera data)."""
    from ..voice import service as voice_service

    metrics = voice_service.transcript_metrics(words, answer_text, timing.get("durationS"))
    audio = None
    if pcm:
        try:
            audio = voice_service.audio_metrics(pcm)
        except Exception as error:
            print(f"[Interview Service] Audio analysis failed: {type(error).__name__}: {error}")

    # Latency = gap between the question audio ending and recording starting
    # (both browser clock) + the first word's offset into the recording.
    latency_s = None
    question_end_ms, recording_start_ms = timing.get("questionEndMs"), timing.get("recordingStartMs")
    if question_end_ms is not None and recording_start_ms is not None and metrics["first_word_start_s"] is not None:
        latency_s = max(0.0, (recording_start_ms - question_end_ms) / 1000.0 + metrics["first_word_start_s"])

    inputs = scoring.AnswerInputs(
        word_count=metrics["word_count"],
        non_answer=metrics["non_answer"],
        wpm=metrics["wpm"],
        filler_rate=metrics["filler_rate"],
        pause_rate=metrics["pause_rate"],
        hedge_rate=metrics["hedge_rate"],
        latency_s=latency_s,
        pitch_st=(audio or {}).get("pitch_st"),
        energy_cv=(audio or {}).get("energy_cv"),
        voiced_s=(audio or {}).get("voiced_s"),
        loudness_dbfs=(audio or {}).get("loudness_dbfs"),
        eye_contact_ratio=(vision or {}).get("eye_contact_ratio"),
        blink_rate_sub=((vision or {}).get("nervousness_subscores") or {}).get("blink_rate"),
        brow_tension_sub=((vision or {}).get("nervousness_subscores") or {}).get("brow_tension"),
        posture_flags_per_min=(vision or {}).get("posture_drifts_per_min"),
        vision_events=(vision or {}).get("events"),
        flags=["stt_failure"] if stt_failed else [],
    )
    # Raw per-word data (with Deepgram's confidence) alongside the aggregate
    # metrics above — not consumed by scoring, kept so the frontend can
    # later flag low-confidence words in the transcript.
    return inputs, {**metrics, **(audio or {}), "latency_s": latency_s, "words": words}


def _debug_log_scores(scores):
    """Tuning aid: SCORING_DEBUG=1 prints every component's raw value and
    score for each scored answer, so thresholds can be tuned on real
    recordings (the report's "How this score was calculated" table shows
    the same data per answer)."""
    if os.getenv("SCORING_DEBUG") != "1":
        return
    rows = ", ".join(f"{name}={row['raw']}->{row['score']}" for name, row in scores["components"].items())
    print(
        f"[Scoring] content={scores['content']} communication={scores['communication']} confidence={scores['confidence']} "
        f"overall={scores['overall']} coverage={scores['coverage']} flags={scores['flags']} | {rows}"
    )


def _score_fields(scores):
    """Per-answer score fields as stored on the answer document. `score` and
    `confidenceScore` keep their legacy names (score = Content)."""
    _debug_log_scores(scores)
    evaluation = scores["evaluation"] or {}
    return {
        "score": scores["content"],
        "confidenceScore": scores["confidence"],
        "communicationScore": scores["communication"],
        "overallScore": scores["overall"],
        "scoring": {key: value for key, value in scores.items() if key != "evaluation"},
        "evaluation": evaluation,
        "feedbackNote": evaluation.get("feedback"),
    }


def _record_answer(session, question_id, answer_text, inputs, metrics, timing, vision=None):
    """Stores one answer with its provisional scores (evaluation pending) and
    refreshes the session's scores. The LLM evaluation runs afterwards in a
    background task (run_answer_evaluation) and rescores the answer."""
    qid = object_id(question_id)
    if not qid:
        raise BadRequestError("Valid questionId is required.")

    scores = scoring.score_answer(scoring.AnswerInputs.from_doc(inputs.to_doc(), {"status": "pending"}))
    answer = AnswerRepository.create(
        {
            "sessionId": session["_id"],
            "questionId": qid,
            "answerText": answer_text,
            "duration": round(timing.get("durationS") or 0),
            "timing": timing,
            "metrics": metrics,
            "scoringInputs": inputs.to_doc(),
            "vision": vision,  # validated per-answer camera summary, or None
            "wpm": round(metrics["wpm"]) if metrics.get("wpm") is not None else None,
            "tone": metrics.get("tone"),
            **_score_fields(scores),
        }
    )
    InterviewSessionRepository.collection().update_one({"_id": session["_id"]}, {"$addToSet": {"answers": answer["_id"]}})
    _refresh_session_scores(session["_id"])
    return answer


def _rescore_answer(answer, evaluation):
    inputs = scoring.AnswerInputs.from_doc(answer.get("scoringInputs"), evaluation)
    AnswerRepository.update_by_id(answer["_id"], _score_fields(scoring.score_answer(inputs)))


def _answers_in_order(session_id):
    order = {question["_id"]: question.get("order", 0) for question in QuestionRepository.find_for_session(session_id)}
    return sorted(AnswerRepository.find_for_session(session_id), key=lambda answer: order.get(answer["questionId"], 0))


def _refresh_session_scores(session_id):
    """Session scores = mean of the non-null per-answer scores, recomputed
    from the stored answers every time one changes (answer saved, evaluation
    landed, stale evaluation expired) so nothing is ever stale or partial."""
    answers = [answer for answer in _answers_in_order(session_id) if answer.get("scoring")]
    answer_scores = [{**answer["scoring"], "evaluation": answer.get("evaluation")} for answer in answers]
    summary = scoring.summarize_session(answer_scores, wpms=[(answer.get("metrics") or {}).get("wpm") for answer in answers])
    feedback = scoring.session_feedback(answer_scores, summary["component_means"])
    InterviewSessionRepository.collection().update_one(
        {"_id": session_id},
        {
            "$set": {
                "confidenceScore": summary["confidence"],
                "communicationScore": summary["communication"],
                "answerQuality": summary["content"],
                "overallScore": summary["overall"],
                "answersCounted": summary["answers_counted"],
                "gatedAnswers": summary["gated_answers"],
                "confidenceVariation": summary["confidence_variation"],
                "speechPace": summary["wpm"],
                "fillerWordCount": sum((answer.get("metrics") or {}).get("filler_count") or 0 for answer in answers),
                "duration": sum(answer.get("duration") or 0 for answer in answers),
                "scoresProvisional": summary["provisional"],
                "evaluationAverages": summary["evaluation_averages"],
                "componentMeans": summary["component_means"],
                "visionEvents": _session_vision_events(answers),
                "scoringVersion": scoring.SCORING_VERSION,
                "weakAreas": feedback["weak_areas"],
                "sessionFeedback": {key: feedback[key] for key in ("enough_data", "strengths", "weaknesses", "recommendations")},
                "updatedAt": now_utc(),
            }
        },
    )


def _session_vision_events(answers):
    """Sum of per-answer camera episodes; None when no answer had camera data."""
    visions = [answer.get("vision") for answer in answers if answer.get("vision")]
    if not visions:
        return None
    totals = {}
    for vision in visions:
        for name, event in (vision.get("events") or {}).items():
            total = totals.setdefault(name, {"count": 0, "total_ms": 0})
            total["count"] += event.get("count", 0)
            total["total_ms"] += event.get("total_ms", 0)
    return {**totals, "answers_with_camera": len(visions)}


def run_answer_evaluation(answer_id):
    """Background task (scheduled by the answer route after its response is
    sent, so it never delays the next question): LLM-evaluates one answer,
    rescores it and refreshes the session."""
    answer = AnswerRepository.find_by_id(answer_id)
    if not answer or (answer.get("evaluation") or {}).get("status") != "pending":
        return
    session = InterviewSessionRepository.find_by_id(answer["sessionId"])
    question = QuestionRepository.find_by_id(answer["questionId"])
    if not session or not question:
        return
    try:
        evaluation = question_gen_service.evaluate_answer(
            session.get("jobRole", "General"),
            question.get("questionText", ""),
            answer.get("answerText", ""),
            session.get("jobDescription", ""),
            session.get("resumeSummary", ""),
            difficulty=None,
            log_context={"sessionId": str(session["_id"]), "answerId": str(answer["_id"])},
        )
    except Exception as error:
        print(f"[Interview Service] Answer evaluation crashed: {type(error).__name__}: {error}")
        evaluation = {"status": "failed"}
    _rescore_answer(answer, evaluation)
    _refresh_session_scores(session["_id"])


def _age_seconds(created_at):
    if created_at is None:
        return 0.0
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return (now_utc() - created_at).total_seconds()


def _expire_stale_evaluations(session_id):
    """A pending evaluation older than EVALUATION_STALE_S was lost (e.g. the
    server restarted mid-task): mark it failed so the report stops showing
    "Evaluating..." forever. Returns True if anything changed."""
    changed = False
    for answer in AnswerRepository.find_for_session(session_id):
        if (answer.get("evaluation") or {}).get("status") == "pending" and _age_seconds(answer.get("createdAt")) > K.EVALUATION_STALE_S:
            _rescore_answer(answer, {"status": "failed"})
            changed = True
    if changed:
        _refresh_session_scores(session_id)
    return changed


def _evaluation_pending(session_id):
    return any((answer.get("evaluation") or {}).get("status") == "pending" for answer in AnswerRepository.find_for_session(session_id))


def _build_qa_pairs(session_id):
    questions = QuestionRepository.find_for_session(session_id)
    answers = AnswerRepository.find_for_session(session_id)
    answers_by_question = {str(answer["questionId"]): answer for answer in answers}
    return [
        {
            "question_number": question.get("order"),
            "question": question.get("questionText"),
            "answer": answers_by_question.get(str(question["_id"]), {}).get("answerText", "No answer detected"),
        }
        for question in questions
        if str(question["_id"]) in answers_by_question
    ]


# ---- public service functions (called by routers, and by `user`/`feedback`/`voice`) ----

def create_setup(user, job_role, job_description, file_bytes=None, filename=None, start_difficulty=None):
    job_role = (job_role or "").strip()
    job_description = (job_description or "").strip()
    if not job_role or not question_gen_service.is_valid_job_role(job_role):
        raise BadRequestError("Enter a valid job role.")

    session, resume_context = _create_session(user["_id"], job_role, job_description, file_bytes, filename, user.get("resume"), start_difficulty=start_difficulty)
    questions = _ensure_questions(session, 1)
    first_question = _question_payload(questions[0]) if questions else None
    return {
        "success": True,
        "sessionId": str(session["_id"]),
        "contextUsed": session.get("contextUsed"),
        "firstQuestion": first_question,
        "totalQuestions": TOTAL_INTERVIEW_QUESTIONS,
        "resumeSummary": resume_context["resumeSummary"],
        "charactersExtracted": resume_context["resumeTextCharacters"],
    }


def select_mode(user, session_id, mode):
    if mode not in ["tutor", "mock"]:
        raise BadRequestError("Mode must be tutor or mock.")
    session = get_owned_session(session_id, user["_id"])
    InterviewSessionRepository.collection().update_one(
        {"_id": session["_id"]},
        {"$set": {"mode": mode, "status": "active", "updatedAt": now_utc()}},
    )
    session["mode"] = mode
    session["status"] = "active"
    questions = _ensure_questions(session, 1)
    first_question = _question_payload(questions[0]) if questions else None
    return {
        "success": True,
        "sessionId": str(session["_id"]),
        "mode": mode,
        "firstQuestion": first_question,
        "totalQuestions": TOTAL_INTERVIEW_QUESTIONS,
        "contextUsed": session.get("contextUsed"),
    }


def get_questions(user, session_id):
    session = get_owned_session(session_id, user["_id"])
    return [_question_payload(question) for question in _ensure_questions(session, 1)]


def prefetch_next_question(user, session_id, current_order=0, question_id=None):
    session = get_owned_session(session_id, user["_id"])
    questions = _ensure_questions(session, 1)

    current_order = int(current_order or 0)
    if question_id:
        current = next((item for item in questions if str(item["_id"]) == str(question_id)), None)
        current_order = int(current.get("order", 0)) if current else current_order

    if current_order < 1:
        current_order = 1

    next_order = current_order + 1
    if next_order > TOTAL_INTERVIEW_QUESTIONS:
        return {"success": True, "nextQuestion": None, "totalQuestions": TOTAL_INTERVIEW_QUESTIONS}

    questions = _ensure_questions(session, next_order)
    next_question = next((item for item in questions if int(item.get("order", 0)) == next_order), None)
    return {
        "success": True,
        "nextQuestion": _question_payload(next_question) if next_question else None,
        "totalQuestions": TOTAL_INTERVIEW_QUESTIONS,
    }


def get_question_audio(user, session_id, question_id):
    session = get_owned_session(session_id, user["_id"])
    questions = _ensure_questions(session, 1)
    question = next((item for item in questions if str(item["_id"]) == str(question_id)), None)
    if not question:
        raise NotFoundError("Question not found for this interview session.")

    cached_audio = question.get("audioBase64")
    cached_mime = question.get("audioMimeType") or "audio/wav"
    if cached_audio:
        return {
            "success": True,
            "questionId": str(question["_id"]),
            "audioBase64": cached_audio,
            "audio_base64": cached_audio,
            "mimeType": cached_mime,
            "cached": True,
        }

    try:
        audio_base64 = question_gen_service.synthesize_speech(question.get("questionText", ""))
    except SpeechServiceError as error:
        raise ServiceUnavailableError(str(error)) from error
    QuestionRepository.update_by_id(question["_id"], {"audioBase64": audio_base64, "audioMimeType": "audio/wav", "audioGeneratedAt": now_utc()})
    return {
        "success": True,
        "questionId": str(question["_id"]),
        "audioBase64": audio_base64,
        "audio_base64": audio_base64,
        "mimeType": "audio/wav",
        "cached": False,
    }


def mark_question_asked(user, session_id, question_id):
    """Called by the frontend the moment a question actually becomes the one
    on screen (not when it's merely prefetched in the background for audio
    caching). This is what "asked" means for report purposes — see
    get_report below: a question the user was presented with counts even if
    they never submitted an answer for it (interview ended/cancelled mid-
    question), whereas a question that was only ever prefetched and never
    reached should not appear at all."""
    session = get_owned_session(session_id, user["_id"])
    questions = QuestionRepository.find_for_session(session["_id"])
    question = next((item for item in questions if str(item["_id"]) == str(question_id)), None)
    if not question:
        raise NotFoundError("Question not found for this interview session.")
    if not question.get("askedAt"):
        QuestionRepository.update_by_id(question["_id"], {"askedAt": now_utc()})
    return {"success": True}


def partial_transcript(user, session_id, audio_bytes):
    session = get_owned_session(session_id, user["_id"])
    if not audio_bytes or len(audio_bytes) < 1000:
        return {"transcript": ""}
    from ..voice import service as voice_service

    try:
        result = voice_service.transcribe(audio_bytes, "audio/webm", keywords=_voice_keywords_for_session(session))
        return {"transcript": result["transcript"]}
    except Exception:
        return {"transcript": ""}


def _parse_json(raw):
    try:
        return json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None


def _timing(duration=None, question_end_ms=None, recording_start_ms=None):
    """Client-sent answer timing (all optional; browser clock). duration is
    this answer's recording length in seconds."""
    duration_s = _to_float(duration)
    return {
        "durationS": duration_s if duration_s is not None and duration_s >= 0 else None,
        "questionEndMs": _to_float(question_end_ms),
        "recordingStartMs": _to_float(recording_start_ms),
    }


def submit_answer(user, session_id, question_id, live_transcript="", audio_bytes=None, audio_mimetype=None, duration=0, question_end_ms=None, recording_start_ms=None, vision_json=""):
    """Returns (response, background_job). Fast path: the answer is stored
    from the live transcript and the next question goes straight back; the
    slow work (Deepgram batch STT on the full recording, librosa audio
    analysis, LLM evaluation) is `background_job`, which the router runs
    after the response is sent."""
    session = get_owned_session(session_id, user["_id"])
    questions = _ensure_questions(session, 1)
    question_index = next((index for index, question in enumerate(questions) if str(question["_id"]) == str(question_id)), -1)
    if question_index == -1:
        raise BadRequestError("Question does not belong to this session.")

    live_transcript = (live_transcript or "").strip()
    if not live_transcript and not audio_bytes:
        raise BadRequestError("Recorded audio is required for Deepgram transcription.")

    from ..voice import service as voice_service

    timing = _timing(duration, question_end_ms, recording_start_ms)
    vision = vision_service.validate_answer_vision(_parse_json(vision_json))
    # Taken now, not in the background: the next answer's live connection
    # would otherwise buffer into the same slot.
    pcm = voice_service.take_buffered_pcm(session_id) if audio_bytes else None

    if live_transcript:
        answer_text = live_transcript
        transcript_source = "live_pending"
        # Text-only measurements are instant; the background job replaces
        # them with the full-recording transcript + audio analysis.
        inputs, metrics = _measure_answer(answer_text, [], None, timing, stt_failed=False, vision=vision)
    else:
        # No live transcript (live socket failed): transcribe inline so an
        # empty recording can still be rejected and re-recorded. Slow, but
        # only on this degraded path.
        stt_result = voice_service.transcribe(audio_bytes, audio_mimetype, keywords=_voice_keywords_for_session(session))
        answer_text = stt_result["transcript"]
        if not answer_text:
            raise UnprocessableEntityError("No speech was detected. Please record your answer again.")
        transcript_source = "recorded_audio"
        inputs, metrics = _measure_answer(answer_text, stt_result["words"], pcm, timing, stt_failed=False, vision=vision)
        audio_bytes = None  # already transcribed; the background job only evaluates

    answer = _record_answer(session, question_id, answer_text, inputs, metrics, timing, vision)
    if question_index + 1 < len(questions):
        next_question = _question_payload(questions[question_index + 1])
    elif len(questions) < TOTAL_INTERVIEW_QUESTIONS:
        questions = _ensure_questions(session, len(questions) + 1)
        next_question = _question_payload(questions[question_index + 1])
    else:
        next_question = None

    answer_id = str(answer["_id"])
    if audio_bytes:
        background_job = functools.partial(process_recorded_answer, answer_id, audio_bytes, audio_mimetype, pcm)
    else:
        background_job = functools.partial(run_answer_evaluation, answer_id)
    response = {
        "success": True,
        "transcript": answer_text,
        "serverTranscript": answer_text,
        "transcriptSource": transcript_source,
        "nextQuestion": next_question,
        "totalQuestions": TOTAL_INTERVIEW_QUESTIONS,
        # Provisional until the background work lands; may be null.
        "confidenceScore": answer.get("confidenceScore"),
        "answerId": answer_id,
    }
    return response, background_job


def process_recorded_answer(answer_id, audio_bytes, audio_mimetype, pcm):
    """Background job for a submitted answer: Deepgram batch STT on the full
    recording (more accurate than the live transcript, and gives word
    timestamps), audio analysis on the buffered PCM, then the LLM
    evaluation. The report shows "Evaluating..." until it finishes."""
    from ..voice import service as voice_service

    answer = AnswerRepository.find_by_id(answer_id)
    session = InterviewSessionRepository.find_by_id(answer["sessionId"]) if answer else None
    if not answer or not session:
        return

    audio_transcript, words = "", []
    try:
        stt_result = voice_service.transcribe(audio_bytes, audio_mimetype, keywords=_voice_keywords_for_session(session))
        audio_transcript = stt_result["transcript"]
        words = stt_result["words"] if audio_transcript else []
    except Exception as error:
        print(f"[Interview Service] Background transcription failed: {type(error).__name__}: {error}")

    debug_audio.save_answer_audio(
        session["_id"],
        answer["_id"],
        audio_bytes=audio_bytes,
        audio_mimetype=audio_mimetype,
        pcm_bytes=pcm,
        meta={
            "questionId": str(answer.get("questionId")),
            "liveTranscript": answer.get("answerText"),
            "batchTranscript": audio_transcript,
            "deepgramModel": os.getenv("DEEPGRAM_STT_MODEL", "nova-2"),
            "deepgramLanguage": os.getenv("DEEPGRAM_LANGUAGE", "en-US"),
        },
    )

    # The full recording is the source of truth; the live transcript stays
    # only when batch STT heard nothing.
    answer_text = audio_transcript or answer.get("answerText", "")
    inputs, metrics = _measure_answer(answer_text, words, pcm, answer.get("timing") or {}, stt_failed=not audio_transcript, vision=answer.get("vision"))
    AnswerRepository.update_by_id(
        answer["_id"],
        {
            "answerText": answer_text,
            "transcriptSource": "recorded_audio" if audio_transcript else "live_fallback",
            "metrics": metrics,
            "scoringInputs": inputs.to_doc(),
            "wpm": round(metrics["wpm"]) if metrics.get("wpm") is not None else None,
            "tone": metrics.get("tone"),
        },
    )
    run_answer_evaluation(answer_id)


def end_interview(user, session_id):
    """If the session ends with zero answers given, there is nothing to score
    — scores stay null rather than fabricating a result for an interview
    that didn't happen."""
    session = get_owned_session(session_id, user["_id"])
    # Not waiting for in-flight answer processing: the summary and report
    # show "Evaluating..." and auto-refresh until it lands, so ending is
    # instant.
    _refresh_session_scores(session["_id"])
    # Recompute vision scores here, not just in _record_answer: the browser
    # flushes its final summary window after the last answer is submitted,
    # right before calling this endpoint, so the last _record_answer never
    # saw it.
    updates = {"status": "completed", "updatedAt": now_utc(), **_vision_updates(session["_id"])}
    InterviewSessionRepository.collection().update_one({"_id": session["_id"]}, {"$set": updates})
    # Only clear once the final scores are safely written (update_one raises
    # on failure, so we never get here in that case).
    vision_service.clear_session(session["_id"])
    return {"success": True, "sessionId": str(session["_id"])}


def _scored_session(user, session_id):
    """Owned session with stale evaluations expired (re-read if that changed
    its scores)."""
    session = get_owned_session(session_id, user["_id"])
    if _expire_stale_evaluations(session["_id"]):
        session = get_owned_session(session_id, user["_id"])
    return session


def _session_scores(session):
    """Report-facing score block. Null = not available; legacy
    answerQuality now holds Content (LLM evaluation)."""
    return {
        "confidence": scoring.session_score(session, "confidenceScore"),
        "communication": scoring.session_score(session, "communicationScore"),
        "answerQuality": scoring.session_score(session, "answerQuality"),
    }


def get_summary(user, session_id):
    session = _scored_session(user, session_id)
    questions = QuestionRepository.find_for_session(session["_id"])
    answers = AnswerRepository.find_for_session(session["_id"])
    answers_by_question = {str(answer["questionId"]): answer for answer in answers}
    answer_transcripts = [
        {
            "question": question.get("order"),
            "questionText": question.get("questionText"),
            "answerText": answers_by_question.get(str(question["_id"]), {}).get("answerText", ""),
            # Per-answer LLM evaluation for the end-of-session feedback card.
            "evaluation": answers_by_question.get(str(question["_id"]), {}).get("evaluation") or {},
            "adaptiveBand": question.get("adaptiveBand"),
            "adaptiveNote": adaptive.wording(question.get("adaptiveTrace"), question.get("difficultyCheck")),
        }
        for question in questions
        if str(question["_id"]) in answers_by_question
    ]
    return {
        "jobRole": session.get("jobRole"),
        "mode": session.get("mode"),
        "createdAt": iso_date(session.get("createdAt")),
        "duration": session.get("duration", 0),
        "overallScore": scoring.session_score(session, "overallScore"),
        "answersCounted": session.get("answersCounted"),
        "gatedAnswers": session.get("gatedAnswers"),
        "scores": _session_scores(session),
        "scoresProvisional": session.get("scoresProvisional", False),
        "evaluationPending": _evaluation_pending(session["_id"]),
        "stats": {
            "questionsAnswered": len(answer_transcripts),
            "fillerWords": session.get("fillerWordCount", 0),
            "avgEyeContact": _vision_field(session, "eyeContactScore"),
            # Mean of per-answer WPM (null when no answer had enough speech).
            "speechPace": session.get("speechPace"),
            "postureScore": _vision_field(session, "postureScore"),
        },
        "answers": answer_transcripts,
        "fullTranscript": "\n\n".join(
            f"Q{item['question']}: {item['questionText']}\nAnswer: {item['answerText']}"
            for item in answer_transcripts
            if item.get("answerText")
        ),
        # First evaluation-derived recommendation; null with too little data.
        "feedbackMessage": next(iter((session.get("sessionFeedback") or {}).get("recommendations") or []), None),
        # Evaluation-derived weak points (no extra LLM call); empty with
        # feedbackEnoughData = false when fewer than 2 answers were evaluated.
        "weaknesses": (session.get("sessionFeedback") or {}).get("weaknesses", []),
        "feedbackEnoughData": (session.get("sessionFeedback") or {}).get("enough_data", False),
    }


REPORT_METRIC_KEYS = (
    "word_count", "wpm", "wpm_source", "filler_count", "filler_rate", "hedge_count", "hedge_rate",
    "long_pause_count", "pause_rate", "latency_s", "voiced_s", "pitch_st", "energy_cv", "loudness_dbfs", "tone", "words",
)


def _answer_breakdown(question, answer):
    scoring_doc = answer.get("scoring") or {}
    metrics = answer.get("metrics") or {}
    # Answers from before real scoring have random score/confidenceScore and
    # a fixed feedbackNote: report them as unavailable.
    legacy = not scoring_doc
    return {
        "question": question.get("order"),
        "questionText": question.get("questionText"),
        "answerText": answer.get("answerText", ""),
        # Legacy names: answerScore = Content, confidenceLevel = Confidence.
        "answerScore": None if legacy else answer.get("score"),
        "confidenceLevel": None if legacy else answer.get("confidenceScore"),
        "communicationScore": answer.get("communicationScore"),
        "overallScore": answer.get("overallScore"),
        "wpm": answer.get("wpm"),
        "feedbackNote": None if legacy else answer.get("feedbackNote"),
        "answered": True,
        "evaluation": answer.get("evaluation") or {},
        "scoring": {key: scoring_doc.get(key) for key in ("components", "coverage", "flags", "provisional", "contentEvaluated", "inputs_used", "overall_gated", "gate_reason")},
        "metrics": {key: metrics.get(key) for key in REPORT_METRIC_KEYS},
        "vision": _answer_vision_view(answer.get("vision")),
        # Adaptive-difficulty band this question was generated for; null when
        # the question predates the feature (see question_gen/adaptive.py).
        "adaptiveBand": question.get("adaptiveBand"),
        "adaptiveNote": adaptive.wording(question.get("adaptiveTrace"), question.get("difficultyCheck")),
    }


def _answer_vision_view(vision):
    if not vision:
        return None
    return {
        "eyeContact": round(vision["eye_contact_ratio"] * 100),
        "nervousness": round(vision["nervousness_score"] * 100),
        "faceVisible": round(vision["face_visible_ratio"] * 100),
        "postureDrifts": vision["posture_drift_count"],
        "events": vision["events"],
    }


def get_report(user, session_id):
    session = _scored_session(user, session_id)
    # Read-only: don't call _ensure_questions here — it can trigger LLM
    # generation as a side effect, which has no business happening while
    # someone is just viewing a report.
    questions = QuestionRepository.find_for_session(session["_id"])
    answers = AnswerRepository.find_for_session(session["_id"])
    answers_by_question = {str(answer["questionId"]): answer for answer in answers}

    breakdown = []
    for question in questions:
        # A question only shows up here if the user actually saw it — either
        # it was answered, or it was marked "asked" the moment it became the
        # on-screen question (see mark_question_asked). Prefetched-only
        # questions (fetched ahead in the background for smooth audio
        # playback, never actually reached) have neither, so they're
        # correctly excluded.
        answer = answers_by_question.get(str(question["_id"]))
        if answer is None and not question.get("askedAt"):
            continue
        if answer is not None:
            breakdown.append(_answer_breakdown(question, answer))
        else:
            breakdown.append(
                {
                    "question": question.get("order"),
                    "questionText": question.get("questionText"),
                    "answerText": "",
                    "answerScore": None,
                    "confidenceLevel": None,
                    "communicationScore": None,
                    "overallScore": None,
                    "wpm": None,
                    "feedbackNote": "Not answered — the interview ended before you responded to this question.",
                    "answered": False,
                    "evaluation": {},
                    "scoring": {},
                    "metrics": {},
                    "adaptiveBand": question.get("adaptiveBand"),
                    "adaptiveNote": adaptive.wording(question.get("adaptiveTrace"), question.get("difficultyCheck")),
                }
            )

    session_feedback = session.get("sessionFeedback") or {}
    return {
        "sessionMeta": {
            "jobRole": session.get("jobRole"),
            "mode": session.get("mode"),
            "date": iso_date(session.get("createdAt")),
            "duration": session.get("duration", 0),
        },
        "overallScore": scoring.session_score(session, "overallScore"),
        "answersCounted": session.get("answersCounted"),
        "gatedAnswers": session.get("gatedAnswers"),
        "scores": _session_scores(session),
        "scoresProvisional": session.get("scoresProvisional", False),
        # The frontend auto-refreshes while this is true.
        "evaluationPending": _evaluation_pending(session["_id"]),
        "evaluationAverages": session.get("evaluationAverages") or {},
        "confidenceVariation": scoring.session_score(session, "confidenceVariation"),
        "confidenceTrend": [{"question": item["question"], "score": item["confidenceLevel"]} for item in breakdown if item["answered"]],
        # emotionDistribution is real client-side MediaPipe measurement
        # (via the vision module) whenever visionTracked is true; the
        # frontend shows "Not available" otherwise.
        "visionTracked": session.get("visionTracked", False),
        # Hedged, rule-based estimate (blink rate, brow tension, head/eye
        # direction) — null when there's no camera data.
        "nervousnessScore": _vision_field(session, "nervousnessScore"),
        "nervousnessSubscores": _vision_field(session, "nervousnessSubscores"),
        # Per-answer camera episodes summed over the session; null without camera.
        "visionEvents": session.get("visionEvents"),
        "emotionDistribution": session.get("emotionDistribution", {"neutral": 40, "confident": 35, "nervous": 20, "stressed": 5}),
        # Real per-answer wpm (from Track 2) where it was measured; omitted
        # (not faked) for answers that never had audio to analyze.
        "speechPacePerQuestion": [{"question": item["question"], "wpm": item["wpm"]} for item in breakdown if item["wpm"] is not None],
        "answerQualityPerQuestion": [{"question": item["question"], "score": item["answerScore"]} for item in breakdown if item["answered"]],
        # Evaluation-derived (no extra LLM call); empty lists with
        # feedbackEnoughData = false when fewer than 2 answers were evaluated.
        "feedbackEnoughData": session_feedback.get("enough_data", False),
        "strengths": session_feedback.get("strengths", []),
        "weaknesses": session_feedback.get("weaknesses", []),
        "recommendations": session_feedback.get("recommendations", []),
        "questionBreakdown": breakdown,
    }


# ---- read-only admin access (no owner check; see modules/admin) ----------

def get_session_for_admin(session_id):
    """Same shape as get_report()'s questionBreakdown, without the owning-
    user check — the admin module isn't the session's owner. Read-only:
    unlike get_report, this doesn't even call _scored_session/expire stale
    evaluations, since an admin screen refreshing in the background should
    never trigger side effects on someone else's session."""
    sid = object_id(session_id)
    session = InterviewSessionRepository.find_by_id(sid) if sid else None
    if not session:
        return None
    questions = QuestionRepository.find_for_session(session["_id"])
    answers = AnswerRepository.find_for_session(session["_id"])
    answers_by_question = {str(answer["questionId"]): answer for answer in answers}

    breakdown = []
    for question in questions:
        answer = answers_by_question.get(str(question["_id"]))
        if answer is not None:
            breakdown.append(_answer_breakdown(question, answer))
        elif question.get("askedAt"):
            breakdown.append(
                {
                    "question": question.get("order"),
                    "questionText": question.get("questionText"),
                    "answerText": "",
                    "answerScore": None,
                    "confidenceLevel": None,
                    "communicationScore": None,
                    "overallScore": None,
                    "wpm": None,
                    "feedbackNote": None,
                    "answered": False,
                    "evaluation": {},
                    "scoring": {},
                    "metrics": {},
                }
            )
    return {"session": session, "questionBreakdown": breakdown}


# ---- legacy "voice interview" flow (session id in body, not path) --------

def start_voice_interview(user, job_role, job_description, file_bytes=None, filename=None):
    job_role = (job_role or "").strip()
    job_description = (job_description or "").strip()
    if not job_role or not question_gen_service.is_valid_job_role(job_role):
        raise BadRequestError("Enter a valid job role.")

    session, _ = _create_session(user["_id"], job_role, job_description, file_bytes, filename, user.get("resume"), "active")
    questions = _ensure_questions(session, 1)
    first_question = questions[0]
    try:
        audio_base64 = question_gen_service.synthesize_speech(first_question.get("questionText", ""))
    except SpeechServiceError as error:
        raise ServiceUnavailableError(str(error)) from error
    return {
        "success": True,
        "session_id": str(session["_id"]),
        "sessionId": str(session["_id"]),
        "question": first_question.get("questionText"),
        "audio_base64": audio_base64,
        "audioBase64": audio_base64,
        "question_number": 1,
        "total_questions": TOTAL_INTERVIEW_QUESTIONS,
        "context_used": session.get("contextUsed"),
        "contextUsed": session.get("contextUsed"),
    }


def submit_voice_answer(user, session_id, audio_bytes, audio_mimetype, duration=0):
    session = get_owned_session(session_id, user["_id"])
    answered_count = AnswerRepository.count_for_session(session["_id"])
    questions = _ensure_questions(session, min(answered_count + 1, TOTAL_INTERVIEW_QUESTIONS))
    current_question = questions[answered_count] if answered_count < len(questions) else None
    if not current_question:
        InterviewSessionRepository.collection().update_one({"_id": session["_id"]}, {"$set": {"status": "completed", "updatedAt": now_utc()}})
        return {"success": True, "status": "complete", "qa_pairs": _build_qa_pairs(session["_id"])}

    if not audio_bytes:
        raise BadRequestError("Recorded audio is required for Deepgram transcription.")

    from ..voice import service as voice_service

    try:
        stt_result = voice_service.transcribe(audio_bytes, audio_mimetype, keywords=_voice_keywords_for_session(session))
    except SpeechServiceError as error:
        raise ServiceUnavailableError(str(error)) from error
    transcript = stt_result["transcript"]
    pcm = voice_service.take_buffered_pcm(session_id)
    timing = _timing(duration)
    inputs, metrics = _measure_answer(transcript, stt_result["words"], pcm, timing, stt_failed=not transcript)
    answer = _record_answer(session, current_question["_id"], transcript, inputs, metrics, timing)

    if answered_count + 1 < len(questions):
        next_question = questions[answered_count + 1]
    elif answered_count + 1 < TOTAL_INTERVIEW_QUESTIONS:
        questions = _ensure_questions(session, answered_count + 2)
        next_question = questions[answered_count + 1] if answered_count + 1 < len(questions) else None
    else:
        next_question = None
    if not next_question:
        InterviewSessionRepository.collection().update_one({"_id": session["_id"]}, {"$set": {"status": "completed", "updatedAt": now_utc()}})
        return {"success": True, "status": "complete", "transcript": transcript, "qa_pairs": _build_qa_pairs(session["_id"]), "answerId": str(answer["_id"])}

    try:
        audio_base64 = question_gen_service.synthesize_speech(next_question.get("questionText", ""))
    except SpeechServiceError as error:
        raise ServiceUnavailableError(str(error)) from error
    return {
        "success": True,
        "status": "next",
        "transcript": transcript,
        "answerId": str(answer["_id"]),
        "question": next_question.get("questionText"),
        "audio_base64": audio_base64,
        "audioBase64": audio_base64,
        "question_number": next_question.get("order"),
        "total_questions": TOTAL_INTERVIEW_QUESTIONS,
    }


def end_voice_interview(user, session_id):
    session = get_owned_session(session_id, user["_id"])
    InterviewSessionRepository.collection().update_one({"_id": session["_id"]}, {"$set": {"status": "completed", "updatedAt": now_utc()}})
    qa_pairs = _build_qa_pairs(session["_id"])
    return {"success": True, "status": "ended", "questions_answered": len(qa_pairs), "qa_pairs": qa_pairs}


# ---- cross-module entry points (called by `user` and `feedback`) --------

def delete_all_sessions_for_user(user_id):
    sessions = list(InterviewSessionRepository.collection().find({"userId": user_id}, {"_id": 1}))
    session_ids = [session["_id"] for session in sessions]
    if session_ids:
        QuestionRepository.delete_for_sessions(session_ids)
        AnswerRepository.delete_for_sessions(session_ids)
    InterviewSessionRepository.delete_many_for_user(user_id)


def list_completed_sessions_for_user(user_id, *, skip=0, limit=None, mode=None, role=None, search=None):
    """Read primitive used by `feedback` for dashboard/history/insights — feedback.service does the aggregation."""
    import re

    query = {"userId": user_id, "status": "completed"}
    if mode in ("tutor", "mock"):
        query["mode"] = mode
    if role:
        query["jobRole"] = role
    if search:
        query["jobRole"] = {"$regex": re.escape(search), "$options": "i"}

    total = InterviewSessionRepository.count(query)
    items = InterviewSessionRepository.find_many(query, skip=skip, limit=limit)
    return items, total
