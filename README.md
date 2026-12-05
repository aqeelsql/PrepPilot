# ✈ PrepPilot — AI-Powered Interview Preparation Platform

> Built by **Aqeel Tariq** & **Zarrar Gulnawab** — COMSATS University Islamabad
> Supervisor: Dr. Nusrat Shaheen

PrepPilot is a full-stack interview preparation system that blends structured practice, AI-driven question generation, and speech tooling. The backend is a **FastAPI** modular-monolith API backed by MongoDB (this doc previously said Flask — the backend has since been migrated to FastAPI; the module layout described below still applies conceptually), while the frontend is a Next.js 14 / React 18 app. The system supports classic Q&A sessions, guided modes, resume-aware prompts, live speech transcription, and an admin console (see [Admin](#admin)).

---

## ✨ Core Features

- Role-based interview sessions (software, data, PM, HR, fresh graduate)
- JWT-secured authentication and user profile management
- Resume upload and extraction for context-aware questions
- AI question generation (Groq LLM) with deterministic fallback
- Live speech-to-text streaming (Deepgram) for voice interview mode
- Interview history, summaries, and performance insights
- Dashboard stats and progress visualization

---

## 🧭 System Architecture

```
prepPilot/
├── backend/                  # Flask + MongoDB (MVC)
│   ├── app/
│   │   ├── controllers/      # Business logic (C in MVC)
│   │   ├── middleware/       # Auth middleware
│   │   ├── models/           # MongoDB models (M in MVC)
│   │   ├── routes/           # API routes (V/Router in MVC)
│   │   ├── services/         # LLM, resume parser, speech tools
│   │   ├── config.py         # Environment config
│   │   └── extensions.py     # DB, sockets
│   └── run.py                # Backend entry point
│
└── frontend/                 # React 18 SPA
    ├── public/
    └── src/
        ├── components/       # App layout, protected routes, UI helpers
        ├── config/           # Axios base config
        ├── context/          # Auth context and state
        ├── pages/            # Landing, auth, dashboard, interview screens
        └── App.js            # React Router setup
```

---

## ✅ Prerequisites

- **Python** 3.10+
- **Node.js** 18+
- **MongoDB** running locally on port 27017
- (Optional) **Groq API key** for LLM question generation
- (Optional) **Deepgram API key** for live speech transcription

---

## ⚙️ Environment Variables

Create `backend/.env`:

```env
PORT=5001
MONGO_URI=mongodb://localhost:27017/prepPilot
JWT_SECRET=prepPilot_super_secret_jwt_key_2024
JWT_EXPIRES_IN=7d
FLASK_ENV=development
FLASK_DEBUG=1
CLIENT_URL=http://localhost:3000

# LLM (optional)
GROQ_API_KEY=
GROQ_MODEL=llama-3.3-70b-versatile

# Speech (optional) — all Deepgram
DEEPGRAM_API_KEY=
DEEPGRAM_STT_MODEL=nova-2        # batch transcription (full recording)
DEEPGRAM_LIVE_MODEL=nova-2       # streaming transcription (live partials)
DEEPGRAM_LANGUAGE=en-US
DEEPGRAM_TTS_MODEL=aura-orion-en # question text-to-speech
```

---

## 🚀 Quick Start

### 1) Backend Setup (Flask)

```powershell
cd D:\FYP\UI\prepPilot_1\prepPilot\backend
py -m pip install -r requirements.txt
py run.py
```

API base URL: **http://localhost:5001/api**

### 2) Frontend Setup (React)

```powershell
cd D:\FYP\UI\prepPilot_1\prepPilot\frontend
npm install
npm start
```

Web app: **http://localhost:3000**

---

## 🔐 Authentication Flow

1. User registers or logs in
2. Backend returns a JWT
3. Frontend stores it as `prepPilot_token` in `localStorage`
4. Protected requests include `Authorization: Bearer <token>`
5. Token expiry defaults to **7 days** (`JWT_EXPIRES_IN`)

---

## 🔌 API Overview

Base URL: `/api`

### Auth

- `POST /api/auth/register` — Register a new user
- `POST /api/auth/login` — Login and get JWT
- `GET /api/auth/me` — Get current user
- `POST /api/auth/logout` — Logout (token invalidation)

### User

- `GET /api/user/profile` — Get profile
- `PUT /api/user/profile` — Update profile
- `PUT /api/user/password` — Change password
- `PUT /api/user/change-password` — Alias for password change
- `POST /api/user/avatar` — Upload avatar
- `GET /api/user/resume` — Get resume
- `POST /api/user/resume` — Upload resume
- `DELETE /api/user/resume` — Delete resume
- `DELETE /api/user/sessions` — Delete all sessions
- `DELETE /api/user/account` — Delete account

### Dashboard

- `GET /api/dashboard/stats` — Aggregated metrics

### Interview Sessions

- `POST /api/interview/setup` — Create a session
- `POST /api/interview/upload-resume` — Attach resume context
- `PATCH /api/interview/<session_id>/mode` — Select mode
- `GET /api/interview/<session_id>/questions` — Fetch questions
- `POST /api/interview/<session_id>/questions/prefetch` — Prefetch next
- `GET /api/interview/<session_id>/questions/<question_id>/audio` — TTS audio
- `POST /api/interview/<session_id>/partial-transcript` — Save partial STT
- `POST /api/interview/<session_id>/answer` — Submit answer
- `POST /api/interview/<session_id>/end` — End interview
- `GET /api/interview/<session_id>/summary` — Session summary
- `GET /api/interview/<session_id>/report` — Full report

### Voice Interview (streamed)

- `POST /api/interview/start` — Start voice interview
- `POST /api/interview/answer` — Submit voice answer
- `POST /api/interview/end` — End voice interview

### History and Insights

- `GET /api/interviews` — Interview history
- `GET /api/insights` — Weakness and strength insights

### Jobs

- `GET /api/jobs/roles` — Supported role list

### Health

- `GET /api/health` — Service health check

---

## 🔊 Live Transcription (WebSocket)

WebSocket endpoint:

```
ws://localhost:5001/api/interview/live-transcript?token=<JWT>&sessionId=<SESSION_ID>
```

Event types:

- `ready` — Stream initialized (includes sample rate)
- `transcript` — Partial or final transcript chunk
- `speech_started` — Speech detection
- `utterance_end` — Utterance boundary
- `error` — Stream error or auth failure

Client → server control messages: `{"type": "finalize"}` (ask Deepgram to finalize whatever audio it's buffered right now, without closing the connection — the client sends this and waits for `{"type": "finalized"}` before reading the accumulated transcript, so the trailing second or so of an answer isn't read before it's arrived) and `{"type": "CloseStream"}` / `{"type": "stop"}` (end the session).

### Transcript accuracy tuning (optional)

```env
# backend/.env — current values are the defaults, nothing changes unless set
DEEPGRAM_ENDPOINTING_MS=100   # lower = finalizes an utterance sooner (less trailing silence needed)
DEBUG_SAVE_ANSWER_AUDIO=0     # 1 to save each answer's raw audio locally for replay (never commit this on)
```

```env
# frontend/.env.local — current values (all on) are the defaults
NEXT_PUBLIC_STT_ECHO_CANCELLATION=true
NEXT_PUBLIC_STT_NOISE_SUPPRESSION=true
NEXT_PUBLIC_STT_AUTO_GAIN_CONTROL=true
```

With `DEBUG_SAVE_ANSWER_AUDIO=1`, every answer's raw recording (plus the buffered PCM and a sidecar JSON with the transcripts/model used) is saved to `backend/.debug-audio/<sessionId>/<answerId>.*` (gitignored). Replay one, or a whole session, through Deepgram's prerecorded API — optionally with a different model/language than what was used live — with:

```powershell
cd backend
python -m scripts.replay_answer_audio .debug-audio/<sessionId>/<answerId>.webm
python -m scripts.replay_answer_audio .debug-audio/<sessionId> --model nova-3 --language en
```

`DEEPGRAM_ENDPOINTING_MS` and the `NEXT_PUBLIC_STT_*` capture constraints aren't replayable after the fact (they shape the audio itself, live) — A/B those by changing the setting and recording a fresh answer, then compare the saved transcripts/audio the same way.

---

## 🧠 AI Question Generation

The service uses Groq if `GROQ_API_KEY` is set. If missing, the backend falls back to deterministic, role-specific questions so local development still works without an API key.

Quick check:

```
GET /api/interview/test-llm
```

---

## 🎚 Adaptive Difficulty

Always on. Picks each question's difficulty band from the candidate's recent Content scores by adding one instruction line to the question-generation prompt (no new model, no extra LLM call), and the existing question judge verifies a low/high-band question actually matches that band, regenerating it (within the existing attempt/time budget) when it clearly doesn't. See [docs/adaptive_difficulty.md](docs/adaptive_difficulty.md) for the full picture (band table, the difficulty check, retry/fallback rules, the stored trace, limitations).

```env
ADAPTIVE_LOW=50                       # average Content below this is "struggling"
ADAPTIVE_HIGH=75                      # average Content at/above this is "strong"
ADAPTIVE_WINDOW=2                     # number of recent answers averaged
ADAPTIVE_WAIT_SECONDS=2.0             # max wait for the latest answer's evaluation
ADAPTIVE_MAX_DIFFICULTY_RETRIES=2     # regenerations allowed for a difficulty mismatch
```

---

## 🧰 Tech Stack

**Frontend**

- React 18, React Router v6
- Axios
- Recharts

**Backend**

- Flask 3, Flask-Sock, Flask-CORS
- MongoDB with PyMongo
- JWT (PyJWT) + bcrypt
- Groq SDK (LLM)
- Deepgram SDK (STT)
- PyPDF + python-docx (resume parsing)

---

## 🧩 Development Notes

- The backend auto-loads `backend/.env` regardless of working directory.
- CORS uses `CLIENT_URL` plus localhost defaults.
- Voice endpoints and live transcription require valid API keys.
- Frontend proxy is configured to `http://127.0.0.1:5001`.

---

## 🛠 Admin

An admin-only API (`/api/admin/*`) and a separate console at `/admin`, for
platform statistics, user/session/question management, AI usage monitoring,
and a read-only view of the scoring configuration. There is no public way to
become an admin — create the first one with:

```powershell
cd backend
python -m scripts.create_admin
```

Full details (endpoints, security model, screens, manual test checklist) are
in [`docs/admin.md`](docs/admin.md).

---

## 🔮 Future Enhancements

- Adaptive difficulty using performance trends
- Multi-language support for interviews
- Enhanced feedback rubrics and scoring
- Real-time coaching overlays
