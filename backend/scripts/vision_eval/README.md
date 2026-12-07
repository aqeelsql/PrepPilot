# PrepPilot Vision Module Evaluation

A small, fast, reproducible evidence report for PrepPilot's browser-side
vision module (MediaPipe FaceLandmarker + PrepPilot's own threshold
heuristics for smile, eyes-closed, eye contact, posture and a nervousness
estimate). No model is trained here — FaceLandmarker is a pretrained,
third-party model; this evaluates how well PrepPilot's own threshold logic
classifies real labelled images against the app's real, unmodified
thresholds.

This copy lives at `backend/scripts/vision_eval/` inside the main repo
itself (mirroring where the voice evaluation's harness lives, at
`backend/scripts/voice_eval/`) — not committed, just present on disk, the
same way the voice-eval scripts sit there. A second, standalone copy also
exists as its own separate git repo, a sibling of the main repo, at
`D:\FYP\preppilot-vision-eval` (and of the voice evaluation's results
repo, `D:\FYP\voice-eval-results`) — built first per that task's original
"do all of this work in a separate repository" instruction, then copied
in here afterwards on request. Either copy reads the main repo read-only;
neither ever writes into it (confirmed via `git status` in the main repo
before and after every run).

## How it finds the main repo

`config.py` has one setting, `MAIN_REPO`. From this copy's location
(inside the main repo), it defaults to the repo this file is already
sitting inside (three directories up: `vision_eval` -> `scripts` ->
`backend` -> repo root) — the standalone sibling-repo copy's `config.py`
instead defaults to a `../PrepPilot-60/PrepPilot` sibling path, matching
its own location. Either way, set `PREPPILOT_MAIN_REPO` to override it
directly if a checkout ever moves. Every file read from the main repo is
read-only — nothing here ever writes into it.

## What it reuses, unmodified

- `frontend/pages-src/lib/vision/visionConstants.js` — the real thresholds
  (`SMILE_THRESHOLD`, `EYE_BLINK_THRESHOLD`, etc.)
- `frontend/pages-src/lib/vision/landmarkGeometry.js` — the real geometry
  functions (`blendshapeScore`, `faceBoundingBox`)
- `frontend/public/models/face_landmarker.task` + `wasm/` — the real
  FaceLandmarker model and WASM runtime
- `@mediapipe/tasks-vision` — this repo's own `node_modules` copy, pinned
  to the exact version (0.10.14) the main repo currently has installed
- The real backend (`py run.py`) and frontend (`npm run dev`), started
  exactly as they are, only for Part E's integrity check

These are served read-only by `harness_server.py`'s static file routes —
never copied into this repo. `harness.html` restates the (not separately
exported) smile/eyes-closed threshold comparison as a thin, stateless
wrapper around the real imported constants and geometry functions, since
the real logic lives inside `visionSessionTracker.js`'s stateful,
continuous-video `_sample()` method, not as a reusable pure function for a
single still image. This is documented in code comments, not hidden.

## Running it

```
pip install -r requirements.txt
npm install
python run_all.py --yes
```

Writes `reports/vision_eval/<timestamp>/` and overwrites the top-level
`VISION_EVAL_RESULTS.md` with the latest run's headline numbers.

## What was skipped, and why

- **Part B (head pose, yaw/pitch)**: no small, directly degree-labelled,
  non-gated dataset was reachable from this environment. The only mirror
  of a classic benchmark (BIWI Kinect Head Pose) on Hugging Face requires
  a deprecated dataset *script* (declined — that runs third-party code).
- **Eye contact / gaze**: Columbia Gaze requires a registration request —
  skipped, never accepted on the user's behalf.

Both are reported as skipped in every summary, not approximated or faked.

## What this never does

- Never modifies, commits to, or pushes anything in the main PrepPilot repo.
- Never pushes this repo anywhere (local `git init` only, no remote).
- Never reads, prints or logs `backend/.env` or any secret.
- Never accepts a dataset's registration/license agreement on your behalf —
  gated datasets are skipped and reported as skipped.
