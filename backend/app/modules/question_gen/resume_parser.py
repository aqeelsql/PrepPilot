import os
import re

from dotenv import load_dotenv

from ...config import settings

load_dotenv()

# Section headers / terms that show up in real resumes but rarely together in
# other document types (job descriptions, articles, random PDFs). Used as a
# fast, free pre-filter before spending an LLM call on classification.
_RESUME_KEYWORDS = (
    "experience", "education", "skills", "employment", "objective",
    "professional summary", "certification", "certifications", "projects",
    "work history", "professional experience", "university", "college",
    "degree", "references", "achievements", "responsibilities", "resume",
    "curriculum vitae", "internship", "linkedin", "github", "qualifications",
)
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE_RE = re.compile(r"(\+?\d[\d\-\s()]{7,}\d)")


def _looks_like_resume(text):
    """Cheap heuristic: does the extracted text read like a CV at all?
    Used standalone when no Groq key is configured, and as the fallback
    when the LLM call in `is_resume_document` fails or is unavailable."""
    cleaned = (text or "").strip()
    if len(cleaned) < 100:
        return False

    lowered = cleaned.lower()
    keyword_hits = sum(1 for keyword in _RESUME_KEYWORDS if keyword in lowered)
    has_contact_info = bool(_EMAIL_RE.search(cleaned) or _PHONE_RE.search(cleaned))
    # A resume is written about one candidate and almost always carries their
    # contact details; a job description or generic article can rack up the
    # same "skills"/"experience" keyword hits without ever including one, so
    # contact info + a keyword is the strong signal — bare keyword hits alone
    # need a higher bar to avoid classifying a JD as a resume.
    return (has_contact_info and keyword_hits >= 1) or keyword_hits >= 4


def is_resume_document(text):
    """
    Decide whether uploaded/extracted document text is actually a resume/CV
    before it's allowed to feed interview question generation. Heuristic
    keyword/contact-info match first; when a Groq key is configured, an LLM
    call adjudicates the ambiguous cases (e.g. a job posting that happens to
    mention "skills" and "experience" is not a candidate's resume).
    """
    cleaned = (text or "").strip()
    if len(cleaned) < 50:
        return False

    heuristic_match = _looks_like_resume(cleaned)

    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not api_key:
        return heuristic_match

    try:
        from groq import Groq

        client = Groq(api_key=api_key)
        snippet = cleaned[:2500]
        response = client.chat.completions.create(
            model=settings.GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You classify whether a document's text is a personal resume/CV "
                        "(one individual's work experience, education, and skills, written "
                        "to represent them as a job candidate). Reply only YES or NO."
                    ),
                },
                {"role": "user", "content": f"Document text:\n{snippet}\n\nIs this a resume or CV?"},
            ],
            # Same reasoning-model budget note as question_gen/service.py's
            # is_valid_job_role: gpt-oss burns hidden reasoning tokens before
            # the YES/NO, so a small budget silently truncates to "".
            max_tokens=200,
            temperature=0,
        )
        verdict = (response.choices[0].message.content or "").strip().lower()
        if verdict.startswith("yes"):
            return True
        if verdict.startswith("no"):
            return False
    except Exception as e:
        print(f"[Resume Parser] Resume classification failed: {type(e).__name__}: {e}")

    return heuristic_match


def parse_resume(file_bytes, filename):
    """
    Extracts text from uploaded resume file.
    Supports PDF, DOCX, and TXT formats.
    """
    text = ""

    try:
        if filename.lower().endswith(".pdf"):
            text = parse_pdf(file_bytes)
        elif filename.lower().endswith(".docx"):
            text = parse_docx(file_bytes)
        elif filename.lower().endswith(".txt"):
            text = file_bytes.decode("utf-8", errors="ignore")
        else:
            print(f"[Resume Parser] Unsupported format: {filename}")
            return ""

        text = " ".join(text.split())
        print(f"[Resume Parser] Extracted {len(text)} characters")
        return text

    except Exception as e:
        print(f"[Resume Parser] Error: {type(e).__name__}: {e}")
        return ""


def parse_pdf(file_bytes):
    try:
        import io

        import pypdf

        reader = pypdf.PdfReader(io.BytesIO(file_bytes))
        text = ""
        for page in reader.pages:
            text += page.extract_text() or ""
        return text

    except ImportError:
        print("[Resume Parser] pypdf not installed")
        return ""

    except Exception as e:
        print(f"[Resume Parser] PDF error: {e}")
        return ""


def parse_docx(file_bytes):
    """
    Extract text from DOCX using python-docx.
    """
    try:
        import io

        import docx

        doc = docx.Document(io.BytesIO(file_bytes))
        text = "\n".join([para.text for para in doc.paragraphs])
        return text

    except ImportError:
        print("[Resume Parser] python-docx not installed — run: pip install python-docx")
        return ""

    except Exception as e:
        print(f"[Resume Parser] DOCX parse error: {e}")
        return ""


def summarize_resume(resume_text, job_role):
    """
    Uses LLM to extract key relevant info from resume.
    """
    if not resume_text or len(resume_text) < 50:
        return ""

    trimmed = resume_text[:3000]

    prompt = f"""Extract the most relevant information from this resume for a {job_role} interview.

Resume:
{trimmed}

Extract and list:
1. Technical skills and tools
2. Years of experience
3. Most relevant projects or work experience
4. Education relevant to the role
5. Any notable achievements

Keep it concise. Return only the extracted information."""

    groq_key = os.getenv("GROQ_API_KEY")
    if groq_key:
        try:
            from groq import Groq

            client = Groq(api_key=groq_key)
            response = client.chat.completions.create(
                model=settings.GROQ_MODEL,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=500,
                temperature=0.3
            )
            summary = response.choices[0].message.content.strip()
            print("[Resume Parser] Resume summarized successfully")
            return summary

        except Exception as e:
            print(f"[Resume Parser] Summarization error: {e}")
            return trimmed

    return trimmed


def parse_and_summarize(file_bytes: bytes, filename: str, job_role: str = "general"):
    """
    Takes raw bytes + filename (decoupled from any web framework's upload
    object) so both FastAPI's UploadFile and any other caller can use it.

    Rejects anything that doesn't read like an actual resume/CV — the
    extracted text is only summarized (and only ever handed to question
    generation as interview context) once `is_resume_document` confirms it.
    A non-resume upload (job description, random PDF, blank scan, etc.)
    comes back with `isResume: False` and no summary; the caller decides
    what to do with that (interview/service.py turns it into a 400).
    """
    resume_text = parse_resume(file_bytes, filename or "resume")
    if not resume_text or len(resume_text.strip()) < 30:
        return {"resumeText": "", "resumeSummary": "", "charactersExtracted": 0, "isResume": False}

    if not is_resume_document(resume_text):
        print(f"[Resume Parser] Rejected '{filename}' — does not read like a resume/CV")
        return {"resumeText": "", "resumeSummary": "", "charactersExtracted": 0, "isResume": False}

    resume_summary = summarize_resume(resume_text, job_role)
    return {
        "resumeText": resume_text,
        "resumeSummary": resume_summary,
        "charactersExtracted": len(resume_text),
        "isResume": True,
    }
