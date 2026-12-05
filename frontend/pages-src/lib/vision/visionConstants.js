// All vision-analysis thresholds live here as named constants so they can be
// tuned after testing against real webcam sessions, mirroring how
// backend/app/modules/voice/live_tracker.py keeps its pace/pause/pitch
// thresholds as named module-level constants instead of inline magic
// numbers.

// ---- model loading / sampling ----------------------------------------
export const MODEL_ASSET_PATH = '/models/face_landmarker.task';
export const WASM_ASSET_PATH = '/models/wasm';
// 150ms ~= 6.7fps. Coaching feedback, not video analysis — no benefit to
// sampling faster, and it burns CPU/battery for nothing.
export const SAMPLE_INTERVAL_MS = 150;
// Consecutive detectForVideo() failures (GPU delegate unavailable/context
// lost on some hardware) before falling back to the CPU delegate once.
// 5 * 150ms = 0.75s — short enough to recover early in the session, long
// enough that a single transient hiccup doesn't trigger a reload.
export const GPU_FAILURE_CPU_FALLBACK_AFTER = 5;

// ---- blendshape thresholds (raw MediaPipe blendshape scores, 0..1) ----
export const EYE_BLINK_THRESHOLD = 0.5;
// Lowered from an earlier 0.4/0.3 — those were too strict, so smiling and
// brow-tension almost never crossed the threshold and the live feedback
// panel stayed empty. A natural (not exaggerated) smile/frown reliably
// scores in the 0.2-0.4 range from MediaPipe's blendshapes.
export const SMILE_THRESHOLD = 0.22;
export const BROW_TENSION_THRESHOLD = 0.18;

// ---- eye contact = head facing the camera AND eyes looking at it --------
// Head: real 3D yaw/pitch from FaceLandmarker's facial transformation
// matrix (degrees, 0 = facing the camera straight on).
export const HEAD_YAW_MAX_DEG = 20;
export const HEAD_PITCH_MAX_DEG = 20;
// Eyes: MediaPipe eyeLook* blendshapes (0..1, how far the eyes are rotated
// in the head). Looking straight at the camera scores near 0 on all of
// them; reading text low on a laptop screen pushes eyeLookDown up. Raise a
// limit if eye contact reads "away" while the user is looking at the
// camera; lower it if glances away still count as eye contact.
export const GAZE_HORIZONTAL_MAX = 0.45;
export const GAZE_UP_MAX = 0.5;
export const GAZE_DOWN_MAX = 0.55;
// A single glance away shouldn't trigger a nudge — only sustained aversion.
export const GAZE_AWAY_SUSTAINED_SECONDS = 2;

// ---- posture (face-bounding-box drift from a session-start baseline —
// a face-only proxy, NOT true body posture; PoseLandmarker would be needed
// for that, and is out of scope here) ----
// Fraction of frame width/height the face bbox center may drift, or the
// bbox size may change (leaning toward/away from camera), before a frame
// counts as "posture drift".
export const POSTURE_CENTER_DRIFT_RATIO = 0.12;
export const POSTURE_SIZE_DRIFT_RATIO = 0.25;
// Consecutive sampled frames the drift must hold before it's flagged once
// (not re-flagged every single frame while the drift continues).
export const POSTURE_SUSTAINED_FRAMES = Math.round((3 * 1000) / SAMPLE_INTERVAL_MS);

// ---- nervousness heuristic (explainable, rule-based — never presented as
// emotion detection or a psychological/clinical claim) ----
export const BLINK_RATE_WINDOW_SECONDS = 20;
// Roughly double a relaxed adult's typical blink rate (~15-20/min).
export const BLINK_RATE_HIGH_PER_MINUTE = 35;
export const NERVOUSNESS_WEIGHT_BLINK_RATE = 0.35;
export const NERVOUSNESS_WEIGHT_BROW_TENSION = 0.4;
export const NERVOUSNESS_WEIGHT_GAZE_AVERSION = 0.25;

// Don't re-fire the same nudge every sample tick while a condition
// continues to hold.
export const GAZE_NUDGE_COOLDOWN_SECONDS = 6;
export const POSTURE_NUDGE_COOLDOWN_SECONDS = 6;

// ---- periodic summary window sent to the backend -----------------------
export const SUMMARY_WINDOW_MS = 7000;

// ---- per-answer summary (sent with each answer submission) -------------
// Behaviour episodes counted in the report ("looked away 3 times, 8 s").
// A condition must last at least this long to count as one episode, so a
// glance or one bad frame doesn't.
export const EPISODE_MIN_MS = {
  gaze_away: 1000,
  face_lost: 500,
  posture_drift: 1000,
};

// ---- continuous on-screen status readout (expression/smiling/eye contact)
// Separate from the sustained nudges above — this updates frequently so the
// "Live Coaching" panel always shows *something* current instead of only
// reacting to rare sustained-threshold events.
export const STATUS_UPDATE_INTERVAL_MS = 400;

// ---- expression classification (per sampled frame) ---------------------
export const EXPRESSIONS = ['neutral', 'confident', 'nervous', 'stressed'];
