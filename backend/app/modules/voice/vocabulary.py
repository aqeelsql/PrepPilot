import re


TECH_KEYWORDS = [
    "PyTorch",
    "TensorFlow",
    "Keras",
    "scikit-learn",
    "NumPy",
    "pandas",
    "Matplotlib",
    "Seaborn",
    "OpenCV",
    "MediaPipe",
    "Hugging Face",
    "LangChain",
    "Llama",
    "BERT",
    "GPT",
    "React",
    "Redux",
    "JavaScript",
    "TypeScript",
    "Node.js",
    "Express",
    "Flask",
    "Django",
    "FastAPI",
    "MongoDB",
    "PostgreSQL",
    "MySQL",
    "Docker",
    "Kubernetes",
    "AWS",
    "Azure",
    "REST",
    "GraphQL",
    "JWT",
    "OAuth",
    "WebSocket",
]


def _clean_keyword(value):
    cleaned = re.sub(r"\s+", " ", value or "").strip(" -.,:;()[]{}")
    if len(cleaned) < 3 or len(cleaned.split()) > 3:
        return ""
    return cleaned


def build_keywords(job_role="", job_description="", resume_summary="", job_keywords="", limit=40):
    """
    Build Deepgram keyword-boost entries for uncommon technical vocabulary.

    Deepgram expects entries in the form "keyword:intensifier". Keep boosts
    moderate to improve domain terms without forcing false positives.

    Takes plain fields (not a raw interview-session document) — `interview`
    module extracts them from its own session before calling this, since
    `voice` must not reach into another module's collection shape.
    """
    keywords = []
    seen = set()

    def add(term, boost):
        cleaned = _clean_keyword(term)
        if not cleaned:
            return
        key = cleaned.lower()
        if key in seen:
            return
        seen.add(key)
        keywords.append(f"{cleaned}:{boost}")

    for term in TECH_KEYWORDS:
        add(term, "2.8" if term == "PyTorch" else "2.0")

    for value in (job_role, job_description, resume_summary, job_keywords):
        for candidate in re.findall(r"[A-Za-z][A-Za-z0-9+#.\- ]{2,40}", value or ""):
            add(candidate, "1.5")
            if len(keywords) >= limit:
                return keywords

    return keywords[:limit]
