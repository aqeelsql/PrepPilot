import random

from ...shared.errors import BadRequestError, NotFoundError, ServiceUnavailableError, SpeechServiceError, UnprocessableEntityError
from ...shared.utils import iso_date, now_utc, object_id
from ..question_gen import service as question_gen_service
from ..vision import service as vision_service
from .repository import AnswerRepository, InterviewSessionRepository, QuestionRepository

TOTAL_INTERVIEW_QUESTIONS = 8


def _clamp(value, minimum=0, maximum=100):
    return max(minimum, min(maximum, value))


def _random_score(base=72):
    return _clamp(round(base + random.randint(-8, 10)))


def _context_label(job_description="", resume_summary=""):
    return question_gen_service.context_used(job_description, resume_summary)


def _question_payload(question):
    return {"questionId": str(question["_id"]), "questionText": question.get("questionText"), "order": question.get("order")}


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
            generated = question_gen_service.generate_question(
                session.get("jobRole", "General"),
                session.get("jobDescription", ""),
                previous,
                session.get("resumeSummary", ""),
                job_keywords,
            )
            if generated in previous:
                print("[Interview Service] Duplicate question skipped, retrying...")
                break
            QuestionRepository.create_many(session["_id"], [generated])
            questions = _persist_session_questions(session["_id"])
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


def _create_session(user_id, job_role, job_description="", file_bytes=None, filename=None, existing_resume=None, status="setup"):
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
        }
    )
    return session, resume_context


def _record_answer(session, question_id, answer_text="", duration=0, batch=None):
    """`batch` is voice.batch_analyzer's Track 2 output — present whenever the
    answer had recorded audio to analyze, None for the live-transcript-only
    fallback path (no audio at all). Filler-word count and speech pace are
    real measurements when `batch` is present; when it isn't, there is
    nothing real to measure, so they're left unchanged rather than padded
    with random jitter — a missing measurement stays missing, it doesn't
    get faked.

    confidence/communication/answer-quality scores remain heuristic
    estimates (length-based + randomized jitter) — there's no real
    content-quality or vision-based evaluation in this system. The frontend
    labels these as "Estimated" rather than presenting them as measured."""
    qid = object_id(question_id)
    if not qid:
        raise BadRequestError("Valid questionId is required.")

    confidence_score = _random_score(72)
    answer_score = _random_score(78 if len(answer_text) > 80 else 68)
    communication_score = _random_score(76 if len(answer_text) > 40 else 66)

    filler_words = int(session.get("fillerWordCount", 0))
    if batch is not None:
        filler_words += batch["filler_word_count"]

    answer_payload = {
        "sessionId": session["_id"],
        "questionId": qid,
        "answerText": answer_text,
        "duration": int(duration or 0),
        "score": answer_score,
        "confidenceScore": confidence_score,
        "feedbackNote": "Good detail. Keep the answer structured and outcome-focused."
        if len(answer_text) > 80
        else "Add a specific example, action, and measurable result.",
    }
    if batch is not None:
        answer_payload.update(
            {
                "fluencyScore": batch["fluency_score"],
                "tone": batch["tone"],
                "pitchVariation": batch["pitch_variation"],
                "energyVariation": batch["energy_variation"],
                "wpm": batch["wpm"],
            }
        )
    answer = AnswerRepository.create(answer_payload)

    weak_area = {
        "area": "Filler words" if filler_words > 8 else "Answer structure",
        "severity": "critical" if filler_words > 8 else "warning",
        "description": "Frequent filler words may reduce perceived confidence."
        if filler_words > 8
        else "Use situation, action, and result to make answers easier to follow.",
    }
    overall_score = round((confidence_score + communication_score + answer_score) / 3)
    updates = {
        "duration": int(session.get("duration", 0)) + int(duration or 0),
        "confidenceScore": confidence_score,
        "communicationScore": communication_score,
        "answerQuality": answer_score,
        "overallScore": overall_score,
        "fillerWordCount": filler_words,
        "weakAreas": [weak_area],
        "updatedAt": now_utc(),
    }
    # Real client-side MediaPipe measurements when the browser sent any
    # vision_summary windows for this session (camera granted, tracking
    # ran) — falls back to the existing randomized placeholder only when
    # there's nothing real to report (camera declined, or a mock-mode
    # session that never granted video).
    vision_aggregate = vision_service.get_session_aggregate(session["_id"])
    if vision_aggregate is not None:
        updates["eyeContactScore"] = vision_aggregate["eyeContactScore"]
        updates["postureScore"] = vision_aggregate["postureScore"]
        updates["emotionDistribution"] = vision_aggregate["emotionDistribution"]
        updates["visionTracked"] = True
    else:
        updates["eyeContactScore"] = _random_score(70)
        updates["postureScore"] = _random_score(76)
    if batch is not None and batch["wpm"] is not None:
        updates["speechPace"] = batch["wpm"]
    InterviewSessionRepository.collection().update_one(
        {"_id": session["_id"]},
        {"$set": updates, "$addToSet": {"answers": answer["_id"]}},
    )
    session.update(updates)
    return answer, confidence_score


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

def create_setup(user, job_role, job_description, file_bytes=None, filename=None):
    job_role = (job_role or "").strip()
    job_description = (job_description or "").strip()
    if not job_role or not question_gen_service.is_valid_job_role(job_role):
        raise BadRequestError("Enter a valid job role.")

    session, resume_context = _create_session(user["_id"], job_role, job_description, file_bytes, filename, user.get("resume"))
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


def submit_answer(user, session_id, question_id, live_transcript="", audio_bytes=None, audio_mimetype=None, duration=0):
    session = get_owned_session(session_id, user["_id"])
    questions = _ensure_questions(session, 1)
    question_index = next((index for index, question in enumerate(questions) if str(question["_id"]) == str(question_id)), -1)
    if question_index == -1:
        raise BadRequestError("Question does not belong to this session.")

    live_transcript = (live_transcript or "").strip()
    if not live_transcript and not audio_bytes:
        raise BadRequestError("Recorded audio is required for Deepgram transcription.")

    audio_transcript = ""
    batch = None
    if audio_bytes:
        from ..voice import service as voice_service

        stt_result = voice_service.transcribe(audio_bytes, audio_mimetype, keywords=_voice_keywords_for_session(session))
        audio_transcript = stt_result["transcript"]
        # Track 2 (batch speech analysis) runs unconditionally here, for both
        # tutor and mock mode — it's what feeds the final report regardless
        # of whether Track 1 gave live nudges during tutor mode. It analyzes
        # the raw PCM voice.websocket already buffered during the live
        # answer (see pcm_store.py), not the uploaded webm file — `pcm` is
        # None whenever no live-transcript connection ran for this answer,
        # in which case batch stays None and _record_answer falls back to
        # its existing placeholder path.
        pcm = voice_service.take_buffered_pcm(session_id)
        batch = None
        if pcm:
            try:
                batch = voice_service.analyze_answer(pcm, stt_result["words"])
            except Exception as error:
                print(f"[Interview Service] Batch speech analysis failed: {type(error).__name__}: {error}")
                batch = None

    # The full uploaded recording is the source of truth. Live transcript text
    # can be interim/noisy, so use it only when final STT cannot hear speech.
    transcript_source = "recorded_audio" if audio_transcript else "live_fallback"
    answer_text = audio_transcript or live_transcript
    if not answer_text:
        raise UnprocessableEntityError("No speech was detected. Please record your answer again.")

    _, confidence_score = _record_answer(session, question_id, answer_text, duration or 0, batch)
    if question_index + 1 < len(questions):
        next_question = _question_payload(questions[question_index + 1])
    elif len(questions) < TOTAL_INTERVIEW_QUESTIONS:
        questions = _ensure_questions(session, len(questions) + 1)
        next_question = _question_payload(questions[question_index + 1])
    else:
        next_question = None
    return {
        "success": True,
        "transcript": answer_text,
        "serverTranscript": answer_text,
        "transcriptSource": transcript_source,
        "nextQuestion": next_question,
        "totalQuestions": TOTAL_INTERVIEW_QUESTIONS,
        "confidenceScore": confidence_score,
    }


def end_interview(user, session_id):
    """Per-answer scores are already recorded by _record_answer as each
    answer comes in. If the session ends with zero answers given, there is
    nothing to estimate from — leave scores at their defaults (0) rather
    than fabricating a full result for an interview that didn't happen."""
    session = get_owned_session(session_id, user["_id"])
    updates = {}
    updates.update({"status": "completed", "updatedAt": now_utc()})
    InterviewSessionRepository.collection().update_one({"_id": session["_id"]}, {"$set": updates})
    # The per-session in-memory vision accumulator (repository.py in the
    # vision module) has already been folded into eyeContactScore/
    # postureScore/emotionDistribution by the last _record_answer call;
    # nothing more will ever read it once the session is over.
    vision_service.clear_session(session["_id"])
    return {"success": True, "sessionId": str(session["_id"])}


def get_summary(user, session_id):
    session = get_owned_session(session_id, user["_id"])
    questions = QuestionRepository.find_for_session(session["_id"])
    answers = AnswerRepository.find_for_session(session["_id"])
    answers_by_question = {str(answer["questionId"]): answer for answer in answers}
    answer_transcripts = [
        {
            "question": question.get("order"),
            "questionText": question.get("questionText"),
            "answerText": answers_by_question.get(str(question["_id"]), {}).get("answerText", ""),
        }
        for question in questions
        if str(question["_id"]) in answers_by_question
    ]
    return {
        "jobRole": session.get("jobRole"),
        "mode": session.get("mode"),
        "createdAt": iso_date(session.get("createdAt")),
        "duration": session.get("duration", 0),
        "overallScore": session.get("overallScore", 0),
        "scores": {
            "confidence": session.get("confidenceScore", 0),
            "communication": session.get("communicationScore", 0),
            "answerQuality": session.get("answerQuality", 0),
        },
        "stats": {
            "questionsAnswered": len(answer_transcripts),
            "fillerWords": session.get("fillerWordCount", 0),
            "avgEyeContact": session.get("eyeContactScore", 0),
            "speechPace": session.get("speechPace", 0),
            "postureScore": session.get("postureScore", 0),
        },
        "answers": answer_transcripts,
        "fullTranscript": "\n\n".join(
            f"Q{item['question']}: {item['questionText']}\nAnswer: {item['answerText']}"
            for item in answer_transcripts
            if item.get("answerText")
        ),
        "feedbackMessage": "Strong performance. Keep polishing answer structure and consistency."
        if session.get("overallScore", 0) >= 75
        else "Good start. Focus on clear examples, pacing, and confident delivery.",
    }


def get_report(user, session_id):
    session = get_owned_session(session_id, user["_id"])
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
            breakdown.append(
                {
                    "question": question.get("order"),
                    "questionText": question.get("questionText"),
                    "answerText": answer.get("answerText", ""),
                    "answerScore": answer.get("score", 0),
                    "confidenceLevel": answer.get("confidenceScore", 0),
                    "wpm": answer.get("wpm"),
                    "feedbackNote": answer.get("feedbackNote", "Practice with a more specific example and measurable result."),
                    "answered": True,
                }
            )
        else:
            breakdown.append(
                {
                    "question": question.get("order"),
                    "questionText": question.get("questionText"),
                    "answerText": "",
                    "answerScore": 0,
                    "confidenceLevel": 0,
                    "wpm": None,
                    "feedbackNote": "Not answered — the interview ended before you responded to this question.",
                    "answered": False,
                }
            )

    return {
        "sessionMeta": {
            "jobRole": session.get("jobRole"),
            "mode": session.get("mode"),
            "date": iso_date(session.get("createdAt")),
            "duration": session.get("duration", 0),
        },
        "overallScore": session.get("overallScore", 0),
        "scores": {
            "confidence": session.get("confidenceScore", 0),
            "communication": session.get("communicationScore", 0),
            "answerQuality": session.get("answerQuality", 0),
        },
        "confidenceTrend": [{"question": item["question"], "score": item["confidenceLevel"]} for item in breakdown],
        # emotionDistribution is real client-side MediaPipe measurement
        # (via the vision module) whenever visionTracked is true (the
        # session had camera access and the browser sent vision_summary
        # windows); it falls back to the session doc's static default
        # otherwise, and the frontend keys its "(Est.)" label off
        # visionTracked rather than assuming. strengths/weaknesses/
        # recommendations below remain estimates — there's no LLM-based
        # content evaluation in this system. The frontend always labels
        # those "Estimated".
        "visionTracked": session.get("visionTracked", False),
        "emotionDistribution": session.get("emotionDistribution", {"neutral": 40, "confident": 35, "nervous": 20, "stressed": 5}),
        # Real per-answer wpm (from Track 2) where it was measured; omitted
        # (not faked) for answers that never had audio to analyze.
        "speechPacePerQuestion": [{"question": item["question"], "wpm": item["wpm"]} for item in breakdown if item["wpm"] is not None],
        "answerQualityPerQuestion": [{"question": item["question"], "score": item["answerScore"]} for item in breakdown],
        "strengths": ["Clear motivation for the role", "Good baseline speaking pace", "Strong closing statements"],
        "weaknesses": ["Use more measurable outcomes", "Reduce filler words", "Hold eye contact more consistently"],
        "recommendations": [
            "Prepare three STAR stories before the next mock interview.",
            "Practice 60-second answers for common behavioral questions.",
            "Record one answer daily and remove repeated filler phrases.",
        ],
        "questionBreakdown": breakdown,
    }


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
    batch = None
    if pcm:
        try:
            batch = voice_service.analyze_answer(pcm, stt_result["words"])
        except Exception as error:
            print(f"[Interview Service] Batch speech analysis failed: {type(error).__name__}: {error}")
            batch = None
    _record_answer(session, current_question["_id"], transcript, duration or 0, batch)

    if answered_count + 1 < len(questions):
        next_question = questions[answered_count + 1]
    elif answered_count + 1 < TOTAL_INTERVIEW_QUESTIONS:
        questions = _ensure_questions(session, answered_count + 2)
        next_question = questions[answered_count + 1] if answered_count + 1 < len(questions) else None
    else:
        next_question = None
    if not next_question:
        InterviewSessionRepository.collection().update_one({"_id": session["_id"]}, {"$set": {"status": "completed", "updatedAt": now_utc()}})
        return {"success": True, "status": "complete", "transcript": transcript, "qa_pairs": _build_qa_pairs(session["_id"])}

    try:
        audio_base64 = question_gen_service.synthesize_speech(next_question.get("questionText", ""))
    except SpeechServiceError as error:
        raise ServiceUnavailableError(str(error)) from error
    return {
        "success": True,
        "status": "next",
        "transcript": transcript,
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
