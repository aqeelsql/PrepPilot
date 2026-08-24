import os

from dotenv import load_dotenv

load_dotenv()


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
                model="llama-3.3-70b-versatile",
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
    """
    resume_text = parse_resume(file_bytes, filename or "resume")
    resume_summary = summarize_resume(resume_text, job_role)
    return {
        "resumeText": resume_text,
        "resumeSummary": resume_summary,
        "charactersExtracted": len(resume_text),
    }
