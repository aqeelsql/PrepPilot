import os
import random

from flask import jsonify, request
from werkzeug.exceptions import BadRequest, NotFound, ServiceUnavailable

from ..models.interview_model import AnswerModel, InterviewSessionModel, QuestionModel
from ..services.question_generator import context_used, extract_context_keywords, generate_question, is_valid_job_role
from ..services.resume_parser import parse_and_summarize
from ..services.speech_service import SpeechServiceError
from ..services.stt_engine import transcribe_audio
from ..services.stt_vocabulary import build_deepgram_keywords
from ..services.tts_engine import text_to_speech
from ..utils import iso_date, now_utc, object_id

TOTAL_INTERVIEW_QUESTIONS = 8


def _clamp(value, minimum=0, maximum=100):
    return max(minimum, min(maximum, value))


def _random_score(base=72):
    return _clamp(round(base + random.randint(-8, 10)))


def _file_size(file_storage):
    try:
        position = file_storage.stream.tell()
        file_storage.stream.seek(0, os.SEEK_END)
        size = file_storage.stream.tell()
        file_storage.stream.seek(position)
        return size
    except Exception:
        return 0


def _context_label(job_description="", resume_summary=""):
    return context_used(job_description, resume_summary)


def _question_payload(question):
    return {"questionId": str(question["_id"]), "questionText": question.get("questionText"), "order": question.get("order")}


def _get_owned_session(session_id):
    session = InterviewSessionModel.find_owned(session_id, request.user["_id"])
    if not session:
        raise NotFound("Interview session not found.")
    return session


def _persist_session_questions(session_id):
    questions = QuestionModel.find_for_session(session_id)
    InterviewSessionModel.collection().update_one(
        {"_id": session_id},
        {"$set": {"questions": [question["_id"] for question in questions], "updatedAt": now_utc()}},
    )
    return questions


def _ensure_questions(session, minimum=1):
    questions = QuestionModel.find_for_session(session["_id"])
    if len(questions) >= minimum or len(questions) >= TOTAL_INTERVIEW_QUESTIONS:
        return questions

    job_keywords = session.get("jobKeywords", "")
    if not job_keywords and (session.get("jobDescription") or session.get("resumeSummary")):
        try:
            job_keywords = extract_context_keywords(
                session.get("jobRole", "General"),
                session.get("jobDescription", ""),
                session.get("resumeSummary", ""),
            )
            InterviewSessionModel.collection().update_one(
                {"_id": session["_id"]},
                {"$set": {"jobKeywords": job_keywords, "updatedAt": now_utc()}},
            )
            session["jobKeywords"] = job_keywords
        except Exception as kw_error:
            print(f"[Interview Controller] Keyword extraction error: {type(kw_error).__name__}: {kw_error}")

    try:
        while len(questions) < minimum and len(questions) < TOTAL_INTERVIEW_QUESTIONS:
            previous = [question.get("questionText", "") for question in questions]
            generated = generate_question(
                session.get("jobRole", "General"),
                session.get("jobDescription", ""),
                previous,
                session.get("resumeSummary", ""),
                job_keywords,
            )
            if generated in previous:
                print(f"[Interview Controller] Duplicate question skipped, retrying...")
                break
            QuestionModel.create_many(session["_id"], [generated])
            questions = _persist_session_questions(session["_id"])
    except Exception as error:
        print(f"[Interview Controller] Question generation error: {type(error).__name__}: {error}")
    return questions


def _build_resume_context(file_storage, job_role):
    if file_storage:
        filename = file_storage.filename or "resume"
        if not filename.lower().endswith((".pdf", ".docx", ".txt")):
            raise BadRequest("Only PDF, DOCX, and TXT resumes are supported.")
        if _file_size(file_storage) > 10 * 1024 * 1024:
            raise BadRequest("Resume must be 10MB or smaller.")
        parsed = parse_and_summarize(file_storage, job_role)
        return {
            "resumeRef": {"fileName": filename, "fileSize": _file_size(file_storage), "uploadedAt": now_utc()},
            "resumeSummary": parsed["resumeSummary"],
            "resumeTextCharacters": parsed["charactersExtracted"],
        }

    resume = request.user.get("resume") or {}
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


def _create_session(job_role, job_description="", file_storage=None, status="setup"):
    resume_context = _build_resume_context(file_storage, job_role)

    if not is_valid_job_role(job_role):
        raise BadRequest("Enter a valid job role.")

    session = InterviewSessionModel.create(
        {
            "userId": request.user["_id"],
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


def _record_answer(session, question_id, answer_text="", duration=0):
    qid = object_id(question_id)
    if not qid:
        raise BadRequest("Valid questionId is required.")

    confidence_score = _random_score(72)
    answer_score = _random_score(78 if len(answer_text) > 80 else 68)
    communication_score = _random_score(76 if len(answer_text) > 40 else 66)
    filler_add = random.randint(0, 3)
    filler_words = int(session.get("fillerWordCount", 0)) + filler_add

    answer = AnswerModel.create(
        {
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
    )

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
        "speechPace": _random_score(132),
        "fillerWordCount": filler_words,
        "eyeContactScore": _random_score(70),
        "postureScore": _random_score(76),
        "weakAreas": [weak_area],
        "updatedAt": now_utc(),
    }
    InterviewSessionModel.collection().update_one(
        {"_id": session["_id"]},
        {"$set": updates, "$addToSet": {"answers": answer["_id"]}},
    )
    session.update(updates)
    return answer, confidence_score


def _build_qa_pairs(session_id):
    questions = QuestionModel.find_for_session(session_id)
    answers = AnswerModel.find_for_session(session_id)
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


def create_setup():
    payload = request.get_json(silent=True) or {}
    job_role = (
        request.form.get("jobRole")
        or request.form.get("job_role")
        or payload.get("jobRole")
        or payload.get("job_role")
        or ""
    ).strip()
    job_description = (
        request.form.get("jobDescription")
        or request.form.get("job_description")
        or payload.get("jobDescription")
        or payload.get("job_description")
        or ""
    ).strip()
    file_storage = request.files.get("resumeFile") or request.files.get("resume")
    if not job_role or not is_valid_job_role(job_role):
        return jsonify({"success": False, "message": "Enter a valid job role."}), 400
        if not is_valid_job_role(session.get("jobRole")):
            return []

    session, resume_context = _create_session(job_role, job_description, file_storage)
    questions = _ensure_questions(session, 1)
    first_question = _question_payload(questions[0]) if questions else None
    return (
        jsonify(
            {
                "success": True,
                "sessionId": str(session["_id"]),
                "contextUsed": session.get("contextUsed"),
                "firstQuestion": first_question,
                "totalQuestions": TOTAL_INTERVIEW_QUESTIONS,
                "resumeSummary": resume_context["resumeSummary"],
                "charactersExtracted": resume_context["resumeTextCharacters"],
            }
        ),
        201,
    )


def upload_resume_context():
    file_storage = request.files.get("resume") or request.files.get("resumeFile")
    if not file_storage:
        return jsonify({"success": False, "message": "Resume file is required."}), 400
    parsed = parse_and_summarize(file_storage, request.form.get("jobRole") or request.form.get("job_role") or "general")
    return jsonify(
        {
            "success": True,
            "resume_summary": parsed["resumeSummary"],
            "resumeSummary": parsed["resumeSummary"],
            "characters_extracted": parsed["charactersExtracted"],
            "charactersExtracted": parsed["charactersExtracted"],
        }
    )


def select_mode(session_id):
    payload = request.get_json(silent=True) or {}
    mode = payload.get("mode")
    if mode not in ["tutor", "mock"]:
        return jsonify({"success": False, "message": "Mode must be tutor or mock."}), 400
    session = _get_owned_session(session_id)
    InterviewSessionModel.collection().update_one(
        {"_id": session["_id"]},
        {"$set": {"mode": mode, "status": "active", "updatedAt": now_utc()}},
    )
    session["mode"] = mode
    session["status"] = "active"
    questions = _ensure_questions(session, 1)
    first_question = _question_payload(questions[0]) if questions else None
    return jsonify(
        {
            "success": True,
            "sessionId": str(session["_id"]),
            "mode": mode,
            "firstQuestion": first_question,
            "totalQuestions": TOTAL_INTERVIEW_QUESTIONS,
            "contextUsed": session.get("contextUsed"),
        }
    )


def get_questions(session_id):
    session = _get_owned_session(session_id)
    return jsonify([_question_payload(question) for question in _ensure_questions(session, 1)])


def prefetch_next_question(session_id):
    payload = request.get_json(silent=True) or {}
    session = _get_owned_session(session_id)
    questions = _ensure_questions(session, 1)

    current_order = int(payload.get("currentOrder") or payload.get("current_order") or 0)
    question_id = payload.get("questionId") or payload.get("question_id")
    if question_id:
        current = next((item for item in questions if str(item["_id"]) == str(question_id)), None)
        current_order = int(current.get("order", 0)) if current else current_order

    if current_order < 1:
        current_order = 1

    next_order = current_order + 1
    if next_order > TOTAL_INTERVIEW_QUESTIONS:
        return jsonify({"success": True, "nextQuestion": None, "totalQuestions": TOTAL_INTERVIEW_QUESTIONS})

    questions = _ensure_questions(session, next_order)
    next_question = next((item for item in questions if int(item.get("order", 0)) == next_order), None)
    return jsonify(
        {
            "success": True,
            "nextQuestion": _question_payload(next_question) if next_question else None,
            "totalQuestions": TOTAL_INTERVIEW_QUESTIONS,
        }
    )


def get_question_audio(session_id, question_id):
    session = _get_owned_session(session_id)
    questions = _ensure_questions(session, 1)
    question = next((item for item in questions if str(item["_id"]) == str(question_id)), None)
    if not question:
        raise NotFound("Question not found for this interview session.")

    cached_audio = question.get("audioBase64")
    cached_mime = question.get("audioMimeType") or "audio/wav"
    if cached_audio:
        return jsonify(
            {
                "success": True,
                "questionId": str(question["_id"]),
                "audioBase64": cached_audio,
                "audio_base64": cached_audio,
                "mimeType": cached_mime,
                "cached": True,
            }
        )

    try:
        audio_base64 = text_to_speech(question.get("questionText", ""))
    except SpeechServiceError as error:
        raise ServiceUnavailable(str(error)) from error
    QuestionModel.collection().update_one(
        {"_id": question["_id"]},
        {
            "$set": {
                "audioBase64": audio_base64,
                "audioMimeType": "audio/wav",
                "audioGeneratedAt": now_utc(),
                "updatedAt": now_utc(),
            }
        },
    )
    return jsonify(
        {
            "success": True,
            "questionId": str(question["_id"]),
            "audioBase64": audio_base64,
            "audio_base64": audio_base64,
            "mimeType": "audio/wav",
            "cached": False,
        }
    )


def submit_answer(session_id):
    session = _get_owned_session(session_id)
    questions = _ensure_questions(session, 1)
    payload = request.get_json(silent=True) or request.form
    question_id = payload.get("questionId") or payload.get("question_id")
    question_index = next((index for index, question in enumerate(questions) if str(question["_id"]) == str(question_id)), -1)
    if question_index == -1:
        return jsonify({"success": False, "message": "Question does not belong to this session."}), 400

    live_transcript = (payload.get("liveTranscript") or payload.get("live_transcript") or payload.get("transcript") or "").strip()
    file_storage = request.files.get("audio") or request.files.get("file")

    if not live_transcript and not file_storage:
        return jsonify({"success": False, "message": "Recorded audio is required for Deepgram transcription."}), 400

    audio_transcript = ""
    if file_storage:
        audio_transcript = transcribe_audio(file_storage.read(), file_storage.mimetype, keywords=build_deepgram_keywords(session))

    # The full uploaded recording is the source of truth. Live transcript text
    # can be interim/noisy, so use it only when final STT cannot hear speech.
    transcript_source = "recorded_audio" if audio_transcript else "live_fallback"
    answer_text = audio_transcript or live_transcript
    if not answer_text:
        return jsonify({"success": False, "message": "No speech was detected. Please record your answer again."}), 422

    _, confidence_score = _record_answer(session, question_id, answer_text, payload.get("duration") or 0)
    if question_index + 1 < len(questions):
        next_question = _question_payload(questions[question_index + 1])
    elif len(questions) < TOTAL_INTERVIEW_QUESTIONS:
        questions = _ensure_questions(session, len(questions) + 1)
        next_question = _question_payload(questions[question_index + 1])
    else:
        next_question = None
    return jsonify(
        {
            "success": True,
            "transcript": answer_text,
            "serverTranscript": answer_text,
            "transcriptSource": transcript_source,
            "nextQuestion": next_question,
            "totalQuestions": TOTAL_INTERVIEW_QUESTIONS,
            "feedbackTips": [
                "Maintain eye contact with the camera.",
                "Pause briefly before answering follow-up questions.",
                "End with the measurable result of your action.",
            ],
            "confidenceScore": confidence_score,
        }
    )


def end_interview(session_id):
    session = _get_owned_session(session_id)
    if not session.get("overallScore"):
        confidence = _random_score(70)
        communication = _random_score(72)
        answer_quality = _random_score(74)
        overall = round((confidence + communication + answer_quality) / 3)
        updates = {
            "confidenceScore": confidence,
            "communicationScore": communication,
            "answerQuality": answer_quality,
            "overallScore": overall,
            "speechPace": _random_score(132),
            "fillerWordCount": random.randint(2, 10),
            "eyeContactScore": _random_score(72),
            "postureScore": _random_score(76),
        }
    else:
        updates = {}
    updates.update({"status": "completed", "updatedAt": now_utc()})
    InterviewSessionModel.collection().update_one({"_id": session["_id"]}, {"$set": updates})
    return jsonify({"success": True, "sessionId": str(session["_id"])})


def get_summary(session_id):
    session = _get_owned_session(session_id)
    questions = QuestionModel.find_for_session(session["_id"])
    answers = AnswerModel.find_for_session(session["_id"])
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
    return jsonify(
        {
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
    )


def get_report(session_id):
    session = _get_owned_session(session_id)
    questions = _ensure_questions(session, 1)
    answers = AnswerModel.find_for_session(session["_id"])
    answers_by_question = {str(answer["questionId"]): answer for answer in answers}

    breakdown = []
    for question in questions:
        answer = answers_by_question.get(str(question["_id"]), {})
        breakdown.append(
            {
                "question": question.get("order"),
                "questionText": question.get("questionText"),
                "answerText": answer.get("answerText", ""),
                "answerScore": answer.get("score", _random_score(72)),
                "confidenceLevel": answer.get("confidenceScore", _random_score(70)),
                "feedbackNote": answer.get("feedbackNote", "Practice with a more specific example and measurable result."),
            }
        )

    return jsonify(
        {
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
            "emotionDistribution": session.get("emotionDistribution", {"neutral": 40, "confident": 35, "nervous": 20, "stressed": 5}),
            "speechPacePerQuestion": [{"question": item["question"], "wpm": _random_score(132)} for item in breakdown],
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
    )


def start_voice_interview():
    job_role = (request.form.get("jobRole") or request.form.get("job_role") or "").strip()
    job_description = (request.form.get("jobDescription") or request.form.get("job_description") or "").strip()
    if not job_role:
        payload = request.get_json(silent=True) or {}
        job_role = (payload.get("jobRole") or payload.get("job_role") or "").strip()
        job_description = (payload.get("jobDescription") or payload.get("job_description") or "").strip()
    if not job_role or not is_valid_job_role(job_role):
        return jsonify({"success": False, "message": "Enter a valid job role."}), 400

    session, _ = _create_session(job_role, job_description, request.files.get("resume") or request.files.get("resumeFile"), "active")
    questions = _ensure_questions(session, 1)
    first_question = questions[0]
    try:
        audio_base64 = text_to_speech(first_question.get("questionText", ""))
    except SpeechServiceError as error:
        raise ServiceUnavailable(str(error)) from error
    return jsonify(
        {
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
    )


def submit_voice_answer():
    payload = request.form if request.form else request.get_json(silent=True) or {}
    session_id = payload.get("session_id") or payload.get("sessionId")
    session = _get_owned_session(session_id)
    answered_count = AnswerModel.count_for_session(session["_id"])
    questions = _ensure_questions(session, min(answered_count + 1, TOTAL_INTERVIEW_QUESTIONS))
    current_question = questions[answered_count] if answered_count < len(questions) else None
    if not current_question:
        InterviewSessionModel.collection().update_one({"_id": session["_id"]}, {"$set": {"status": "completed", "updatedAt": now_utc()}})
        return jsonify({"success": True, "status": "complete", "qa_pairs": _build_qa_pairs(session["_id"])})

    audio_file = request.files.get("audio") or request.files.get("file")
    if not audio_file:
        return jsonify({"success": False, "message": "Recorded audio is required for Deepgram transcription."}), 400
    try:
        transcript = transcribe_audio(audio_file.read(), audio_file.mimetype, keywords=build_deepgram_keywords(session))
    except SpeechServiceError as error:
        raise ServiceUnavailable(str(error)) from error
    _record_answer(session, current_question["_id"], transcript, payload.get("duration") or 0)

    if answered_count + 1 < len(questions):
        next_question = questions[answered_count + 1]
    elif answered_count + 1 < TOTAL_INTERVIEW_QUESTIONS:
        questions = _ensure_questions(session, answered_count + 2)
        next_question = questions[answered_count + 1] if answered_count + 1 < len(questions) else None
    else:
        next_question = None
    if not next_question:
        InterviewSessionModel.collection().update_one({"_id": session["_id"]}, {"$set": {"status": "completed", "updatedAt": now_utc()}})
        return jsonify({"success": True, "status": "complete", "transcript": transcript, "qa_pairs": _build_qa_pairs(session["_id"])})

    try:
        audio_base64 = text_to_speech(next_question.get("questionText", ""))
    except SpeechServiceError as error:
        raise ServiceUnavailable(str(error)) from error
    return jsonify(
        {
            "success": True,
            "status": "next",
            "transcript": transcript,
            "question": next_question.get("questionText"),
            "audio_base64": audio_base64,
            "audioBase64": audio_base64,
            "question_number": next_question.get("order"),
            "total_questions": TOTAL_INTERVIEW_QUESTIONS,
        }
    )


def partial_transcript(session_id):
    session = _get_owned_session(session_id)
    audio = request.files.get('audio')
    if not audio:
        return jsonify({"transcript": ""}), 200
    audio_bytes = audio.read()
    if len(audio_bytes) < 1000:
        return jsonify({"transcript": ""}), 200
    try:
        transcript = transcribe_audio(audio_bytes, audio.content_type or 'audio/webm', keywords=build_deepgram_keywords(session))
        return jsonify({"transcript": transcript}), 200
    except Exception:
        return jsonify({"transcript": ""}), 200


def end_voice_interview():
    payload = request.get_json(silent=True) or request.form
    session = _get_owned_session(payload.get("session_id") or payload.get("sessionId"))
    InterviewSessionModel.collection().update_one({"_id": session["_id"]}, {"$set": {"status": "completed", "updatedAt": now_utc()}})
    qa_pairs = _build_qa_pairs(session["_id"])
    return jsonify({"success": True, "status": "ended", "questions_answered": len(qa_pairs), "qa_pairs": qa_pairs})
