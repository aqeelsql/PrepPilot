# PrepPilot Backend (FastAPI)

A single FastAPI application organized as a modular monolith: one process, five internally-bounded modules (`user`, `question_gen`, `interview`, `voice`, `feedback`), each with its own `router.py` / `service.py` / `repository.py`. No microservices, no message queue — cross-module calls are plain Python function calls at the `service.py` layer. See `app/main.py` for how the modules are wired together and `app/modules/*/service.py` for each module's public entry points.

This replaces the earlier Flask backend; every public API path is unchanged, so the Next.js frontend needed no changes beyond pointing at this app.

## Setup

```powershell
cd D:\FYP\UI\prepPilot_1\prepPilot\backend
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Run

```powershell
.venv\Scripts\python.exe run.py
```

The API runs on `http://localhost:5001/api` by default (set `PORT` to override). Interactive API docs are available at `http://localhost:5001/docs`.

## Module layout

```text
app/
├── main.py                # mounts every module's router, CORS, error handlers
├── config.py               # .env loading, shared settings
├── database.py             # single Mongo connection
├── modules/
│   ├── user/                # auth, profile, resume metadata, account (users, /api/auth, /api/user(s))
│   ├── question_gen/        # LLM question generation, resume parsing, TTS, /api/jobs/roles
│   ├── interview/            # interview session lifecycle (owns interviewsessions/questions/answers)
│   ├── voice/                # STT + the /api/interview/live-transcript WebSocket
│   └── feedback/             # dashboard/history/insights/summary/report (read-only over interview's data)
└── shared/                  # errors, JWT helpers, proxy-bypass helpers, misc utils
```

## LLM Question Generation

`app/modules/question_gen/service.py` uses Groq when `GROQ_API_KEY` is set, with `GROQ_MODEL` defaulting to `llama-3.3-70b-versatile`. If no key is configured (or the Groq call fails), it falls back to deterministic role-specific questions so the app still works.

## Voice

- Batch transcription (`voice/stt_engine.py`) and TTS (`question_gen/tts.py`) both use Deepgram.
- Live transcription is a WebSocket at `/api/interview/live-transcript` (`voice/websocket.py`). Because Deepgram's live SDK client calls back from its own background thread while FastAPI's WebSocket send is a coroutine, outbound messages are bridged onto the event loop via `asyncio.run_coroutine_threadsafe`, and the SDK's blocking `send`/`start`/`finish` calls run through `asyncio.to_thread` so one connection can't stall the others.
- Speech analysis runs in two tracks, both in `voice/`:
  - **Track 1** (`live_tracker.py`) — live pace/pause/filler-word/tone nudges, tutor mode only, pushed over the same live-transcript WebSocket as a `live_feedback` message. Pace/pause/filler come from Deepgram's word timestamps; pitch/energy come from `aubio` on the raw PCM chunks already being streamed.
  - **Track 2** (`batch_analyzer.py`) — a full-answer fluency/tone score via `librosa.pyin`/`librosa.feature.rms`, for both modes, computed once per answer. It reuses the same raw PCM Track 1 already sees rather than decoding the recorded webm answer — no `ffmpeg`/system audio-decoding dependency anywhere in this path. The hand-off between the WebSocket connection (where the PCM is captured) and the HTTP answer-submission request (where Track 2 runs) is `voice/pcm_store.py`, an in-process buffer keyed by session id.

