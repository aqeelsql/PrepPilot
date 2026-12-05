import os
import re

from groq import Groq

from ...config import settings
from . import evaluator as _evaluator
from . import resume_parser as _resume_parser
from .tts import text_to_speech as _text_to_speech

client = Groq(api_key=os.getenv("GROQ_API_KEY"))
GROQ_MODEL = settings.GROQ_MODEL
# Tried only after GROQ_MODEL has used up GENERATION_RETRIES attempts
# (empty/too-short output, timeout, or any API error — e.g. that model is
# rate-limited or Groq is degraded for it specifically). A different model
# so it isn't necessarily hit by the same failure. Set
# GROQ_MODEL_FALLBACK="" to disable and go straight to the static question.
GROQ_MODEL_FALLBACK = settings.GROQ_MODEL_FALLBACK
# Per generation API call; the judge loop's QUESTION_LOOP_BUDGET_S is the
# real bound on time spent per question (see judge.py).
GENERATION_TIMEOUT_S = 8
GENERATION_MAX_TOKENS = 1000
GENERATION_RETRIES = 3  # attempts on GROQ_MODEL before trying the fallback model
GENERATION_FALLBACK_RETRIES = 2  # attempts on GROQ_MODEL_FALLBACK before the static question


class QuestionGenerationError(RuntimeError):
    pass


_ROLE_HEURISTIC_KEYWORDS = {
    "engineer",
    "developer",
    "analyst",
    "scientist",
    "manager",
    "designer",
    "architect",
    "specialist",
    "administrator",
    "consultant",
    "coordinator",
    "officer",
    "technician",
    "lead",
    "director",
    "intern",
    "trainee",
    "assistant",
}

JOB_ROLES = [
    "Software Engineer",
    "Frontend Developer",
    "Backend Developer",
    "Full Stack Developer",
    "Data Analyst",
    "Data Scientist",
    "Machine Learning Engineer",
    "Cybersecurity Analyst",
    "Product Manager",
    "Project Manager",
    "HR Interview",
]


def list_roles():
    return JOB_ROLES


def is_valid_job_role(job_role):
    cleaned = (job_role or "").strip()
    if not cleaned:
        return False

    if len(cleaned) < 3 or len(cleaned) > 80:
        return False

    alpha_count = len(re.findall(r"[A-Za-z]", cleaned))
    if alpha_count < 3:
        return False

    if re.fullmatch(r"[A-Za-z]{1,3}", cleaned):
        return False

    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if api_key:
        prompt = (
            "Decide if the input is a real job role or professional title. "
            "Return only YES or NO.\n\n"
            f"Input: {cleaned}"
        )
        try:
            response = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[
                    {"role": "system", "content": "You classify job role validity. Reply only YES or NO."},
                    {"role": "user", "content": prompt},
                ],
                # gpt-oss reasoning tokens alone can run 60-90+ on this trivial
                # prompt; a too-small budget truncates before any content is
                # emitted at all (empty string, not a real "NO").
                max_tokens=200,
                temperature=0,
            )
            verdict = (response.choices[0].message.content or "").strip().lower()
            if verdict.startswith("yes"):
                return True
            if verdict.startswith("no"):
                return False
        except Exception as exc:
            print(f"[Question Generator] Job role validation failed: {type(exc).__name__}: {exc}")

    tokens = re.findall(r"[A-Za-z]+", cleaned.lower())
    if len(tokens) >= 2:
        return True
    return any(token in _ROLE_HEURISTIC_KEYWORDS for token in tokens)


def context_used(job_description="", resume_summary=""):
    jd = (job_description or "").strip()
    rs = (resume_summary or "").strip()
    if jd and rs:
        return "job role + description + resume"
    if jd:
        return "job role + description"
    if rs:
        return "job role + resume"
    return "job role only"


def extract_context_keywords(job_role, job_description="", resume_summary=""):
    """
    Extract focused interview topics from JD and/or resume once at session creation.
    Returns a bullet-point list of specific topics to ask questions about.
    """
    jd = (job_description or "").strip()[:2000]
    rs = (resume_summary or "").strip()[:1500]

    if not jd and not rs:
        return ""

    parts = []
    if jd:
        parts.append(f"Job Description:\n{jd}")
    if rs:
        parts.append(f"Candidate Resume Summary:\n{rs}")

    context = "\n\n".join(parts)

    prompt = f"""Extract the key topics for a {job_role} interview from the context below.

{context}

Identify and list as specific bullet points:
- Technical skills and tools the role requires (from job description)
- Specific projects, technologies, or achievements from the candidate's resume
- Key responsibilities or competencies in the job description
- Any skill gaps between what the role requires and what the resume shows

Return 10-14 focused bullet points. Each must be specific (e.g. "REST API design with Flask" not just "APIs").
Return ONLY the bullet list, nothing else."""

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You extract specific interview topics from job descriptions and resumes. Return only a concise bullet list."
                },
                {"role": "user", "content": prompt}
            ],
            # 300 was measured truncating (finish_reason "length") after
            # ~250+ reasoning tokens left almost nothing for the bullet list.
            max_tokens=700,
            temperature=0.1
        )
        keywords = response.choices[0].message.content.strip()
        print(f"[Question Generator] Keywords extracted: {len(keywords)} chars")
        return keywords
    except Exception as e:
        print(f"[Question Generator] Keyword extraction failed: {type(e).__name__}: {e}")
        # Fallback: use first lines of JD as keywords
        lines = [line.strip() for line in (jd or rs).splitlines() if line.strip()]
        return "\n".join(f"- {line}" for line in lines[:12])


def generate_question(job_role, job_description, previous_questions, resume_summary="", job_keywords=""):
    """Question text only (the fixed fallback when the LLM fails). The
    interview uses judge.generate_checked_question instead."""
    text, _is_fallback = generate_question_result(job_role, job_description, previous_questions, resume_summary, job_keywords)
    return text


def _avoid_block(avoid):
    """Rejected questions from the judge loop (question, reason), so a
    regeneration doesn't produce the same bad question again."""
    if not avoid:
        return ""
    lines = "\n".join(f"- {question} (rejected: {reason})" for question, reason in avoid)
    return f"""

These questions were rejected and must not be repeated:
{lines}
Write a different question based on the role, job description or resume."""


def _adaptive_block(adaptive_context):
    """Appended verbatim when adaptive difficulty is on for this question;
    empty string (no change at all) when it isn't — see question_gen/adaptive.py."""
    if not adaptive_context:
        return ""
    return f"\n\n{adaptive_context}"


def generate_question_result(job_role, job_description, previous_questions, resume_summary="", job_keywords="", avoid=None, adaptive_context=None):
    """Returns (question_text, is_fallback). `avoid`: up to the last 3
    (question, reason) pairs rejected by the question judge. `adaptive_context`:
    optional adaptive-difficulty instruction (question_gen/adaptive.py),
    appended to the prompt only when given — None leaves the prompt
    byte-for-byte identical to before adaptive difficulty existed."""

    previous_questions = previous_questions or []
    if previous_questions:
        previous = "\n".join([f"{i+1}. {q}" for i, q in enumerate(previous_questions)])
    else:
        previous = "None"

    jd = (job_description or "").strip()
    rs = (resume_summary or "").strip()
    kw = (job_keywords or "").strip()

    # Priority: use pre-extracted keywords (most focused), then fall back to raw JD/resume
    if kw:
        scope = f"""You are interviewing a candidate for the {job_role} role.

The following key topics have been identified from the job description and the candidate's resume:

{kw}

STRICT RULES:
- Ask questions ONLY about the topics listed above
- Pick a topic that has NOT been covered by previous questions
- Ask about specific skills, projects, tools, or experiences from the list
- Questions must be concrete and testable — no vague or generic questions"""

    elif jd and rs:
        scope = f"""You are interviewing a candidate for this position:

Job Role: {job_role}

Job Description (primary source):
{jd}

Candidate Resume:
{rs}

STRICT RULES:
- Focus on skills and requirements from the job description
- Personalise questions using the candidate's resume details
- Ask about specific projects, tools, or gaps between resume and job requirements
- Do NOT ask generic questions"""

    elif jd:
        scope = f"""You are interviewing a candidate for this position:

Job Role: {job_role}

Job Description:
{jd}

STRICT RULES:
- Ask ONLY about skills and requirements listed in the job description
- Cover technical skills, responsibilities, and competencies from the description
- Do NOT go outside the scope of the job description"""

    else:
        scope = f"""You are interviewing a candidate for the {job_role} role.

STRICT RULES:
- Ask questions relevant to the {job_role} position
- Cover technical skills, tools, and typical responsibilities
- Keep questions professional and role-specific"""

    prompt = f"""{scope}

Questions already asked — do NOT repeat these:
{previous}

Generate exactly ONE new interview question that:
- Is about a topic from above that has not been asked yet
- Is a complete sentence ending with ?
- Is concise and suitable for a spoken voice interview
- Tests real knowledge or experience

Return ONLY the question. No preamble, no numbering.{_avoid_block(avoid)}{_adaptive_block(adaptive_context)}"""

    system_message = f"You are a strict professional interviewer for {job_role}. Return only a single complete interview question ending with ?. No extra text."

    question = _generate_with_model(GROQ_MODEL, system_message, prompt, GENERATION_RETRIES)
    if question:
        return question, False

    if GROQ_MODEL_FALLBACK and GROQ_MODEL_FALLBACK != GROQ_MODEL:
        print(f"[Question Generator] {GROQ_MODEL} failed all attempts — trying fallback model {GROQ_MODEL_FALLBACK}")
        question = _generate_with_model(GROQ_MODEL_FALLBACK, system_message, prompt, GENERATION_FALLBACK_RETRIES)
        if question:
            return question, False

    # Both models exhausted — never block the interview
    print("[Question Generator] All models failed — using fixed fallback question")
    return fallback_question(job_role, previous_questions), True


def _generate_with_model(model, system_message, prompt, max_retries):
    """One model's retry loop. Returns a validated question string, or None
    if every attempt failed (empty/too-short output, timeout, API error) —
    the caller then tries the next model or the fixed fallback question."""
    for attempt in range(max_retries):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_message},
                    {"role": "user", "content": prompt},
                ],
                # gpt-oss spends hidden reasoning tokens first; 300 was measured
                # truncating to EMPTY output once a session had ~6 questions
                # (every later question became a fixed fallback). Measured need:
                # 192-458 tokens; 1000 leaves ~2x headroom.
                max_tokens=GENERATION_MAX_TOKENS,
                temperature=0.7,
                timeout=GENERATION_TIMEOUT_S,
            )

            question = response.choices[0].message.content.strip()
            question = question.strip('"').strip("'").strip()

            if not question:
                print(f"[Question Generator] Empty on {model} attempt {attempt + 1}, retrying...")
                continue

            if not question.endswith("?"):
                if "?" in question:
                    question = question[:question.rfind("?") + 1]
                else:
                    question = question + "?"

            if len(question) < 10:
                print(f"[Question Generator] Too short on {model} attempt {attempt + 1}, retrying...")
                continue

            print(f"[Question Generator] Generated ({model}): {question}")
            return question

        except Exception as e:
            print(f"[Question Generator] Error on {model} attempt {attempt + 1}: {type(e).__name__}: {e}")
            continue

    return None


def fallback_question(job_role, previous_questions):
    """The fixed fallback for the next position, skipping any already asked
    in this session (a repeat would make interview._ensure_questions stop).
    Used for LLM failure and for an exhausted question-judge loop."""
    previous_questions = previous_questions or []
    fallbacks = [
        f"Can you describe your most relevant experience for the {job_role} position?",
        f"What are the key technical skills you bring to this {job_role} role?",
        f"Describe a challenging project you worked on that relates to this role.",
        f"What tools and technologies do you use most in your day-to-day work?",
        f"How do you approach problem solving when you encounter a technical blocker?",
        f"What is your experience with the core responsibilities of this position?",
        f"How do you stay current with new developments in your field?",
        f"Describe your workflow when you start a new project from scratch."
    ]
    asked = set(previous_questions)
    candidates = fallbacks[len(previous_questions):] + fallbacks[: len(previous_questions)]
    return next(
        (question for question in candidates if question not in asked),
        f"What makes you a strong candidate for the {job_role} position?",
    )


# ---- cross-module entry points (called by `user` and `interview`) --------

def parse_and_summarize_resume(file_bytes: bytes, filename: str, job_role: str = "general"):
    return _resume_parser.parse_and_summarize(file_bytes, filename, job_role)


def synthesize_speech(text: str) -> str:
    return _text_to_speech(text)


def generate_checked_question(
    job_role, job_description, previous_questions, resume_summary="", job_keywords="", session_id=None,
    question_index=None, adaptive_context=None, requested_band=None, trace_out=None,
):
    """Next interview question, checked by the question judge; see judge.py."""
    from . import judge  # judge imports this module

    return judge.generate_checked_question(
        job_role, job_description, previous_questions, resume_summary, job_keywords, session_id, question_index,
        adaptive_context, requested_band=requested_band, trace_out=trace_out,
    )


def evaluate_answer(job_role, question, answer_text, job_description="", resume_summary="", difficulty=None, log_context=None):
    """LLM judgement of one answer's substance; see evaluator.py."""
    return _evaluator.evaluate_answer(job_role, question, answer_text, job_description, resume_summary, difficulty, log_context)
