# PrepPilot Flask Backend

This backend is now Python/Flask only. The old Node/Express backend files and dependencies have been removed.

## Setup

```powershell
cd D:\FYP\UI\prepPilot_1\prepPilot\backend
py -m pip install -r requirements.txt
```

## Run

```powershell
py run.py
```

The API runs on `http://localhost:5001/api` by default.

## LLM Question Generation

The question generator from the testing backend has been merged into the Flask MVC service layer at `app/services/question_generator.py`.

It uses Groq when `GROQ_API_KEY` is set, with `GROQ_MODEL` defaulting to `llama-3.3-70b-versatile`. If no key is configured, the service falls back to deterministic role-specific questions so the app still works during local testing.

## Zip Module Mapping

The testing backend modules were merged into the Flask MVC backend like this:

- `modules/question_generator.py` -> `app/services/question_generator.py`
- `modules/resume_parser.py` -> `app/services/resume_parser.py`
- `modules/tts_engine.py` -> `app/services/speech_service.py` and compatibility wrapper `app/services/tts_engine.py`
- `modules/stt_engine.py` -> `app/services/speech_service.py` and compatibility wrapper `app/services/stt_engine.py`

Voice endpoints are exposed under protected interview routes:

- `POST /api/interview/start`
- `POST /api/interview/answer`
- `POST /api/interview/end`

## Seed Data

```powershell
py seed.py
```

Seed login:

```text
Email: test@preppilot.com
Password: password123
```
