// Client-side vision analysis, all local to the browser — see
// backend/app/modules/vision/models.py for why: MediaPipe's WASM build
// reads webcam frames directly off the <video> element with zero network
// round trip, so raw video never has to leave the browser. Only the
// aggregated per-window summary this class emits ever reaches the backend.
//
// Heuristic and explainable throughout, same philosophy as
// backend/app/modules/voice/live_tracker.py's pace/pause/tone tracking: no
// trained emotion-recognition model, just named threshold constants over
// MediaPipe's pretrained FaceLandmarker output (landmarks + blendshapes).
// "Eye contact" is a head-orientation proxy, not literal gaze tracking, and
// "posture" is a face-bounding-box proxy, not true body posture (that would
// need PoseLandmarker, out of scope here) — see visionConstants.js.
// Nervousness is an inspectable weighted heuristic (sub-scores are always
// returned alongside the combined estimate), never presented as a
// diagnosis.

import { FaceLandmarker, FilesetResolver } from '@mediapipe/tasks-vision';
import * as C from './visionConstants';
import { blendshapeScore, estimateYawDegrees, faceBoundingBox } from './landmarkGeometry';

// Loaded once per browser tab and reused across interview sessions/questions
// — the model asset is a few MB, no reason to refetch/reinitialize it for
// every recording.
let landmarkerPromise = null;
const getFaceLandmarker = () => {
  if (!landmarkerPromise) {
    landmarkerPromise = FilesetResolver.forVisionTasks(C.WASM_ASSET_PATH).then((filesetResolver) =>
      FaceLandmarker.createFromOptions(filesetResolver, {
        baseOptions: { modelAssetPath: C.MODEL_ASSET_PATH, delegate: 'GPU' },
        runningMode: 'VIDEO',
        outputFaceBlendshapes: true,
        numFaces: 1,
      })
    );
  }
  return landmarkerPromise;
};

// A transient blink lasts a couple of frames and isn't itself a sign of
// nervousness (blink RATE over a rolling window is — see
// NERVOUSNESS_WEIGHT_BLINK_RATE), so it's deliberately excluded from
// per-frame expression classification below; including it made "nervous"
// fire on every ordinary blink, which is what made this feel inaccurate.
const classifyExpression = ({ smileScore, browTension, eyeContact }) => {
  if (smileScore > C.SMILE_THRESHOLD) return 'confident';
  if (browTension > C.BROW_TENSION_THRESHOLD) return 'stressed';
  if (!eyeContact) return 'nervous';
  return 'neutral';
};

const emptyWindow = () => ({
  windowStart: Date.now(),
  frames: 0,
  eyeContactFrames: 0,
  eyesClosedFrames: 0,
  nervousnessSum: 0,
  blinkRateSum: 0,
  browTensionSum: 0,
  postureFlagCount: 0,
  expressionCounts: { neutral: 0, confident: 0, nervous: 0, stressed: 0 },
});

export class VisionSessionTracker {
  constructor({ onSummary, onNudge, onStatus } = {}) {
    this.onSummary = onSummary || (() => {});
    this.onNudge = onNudge || (() => {});
    // Fires frequently (every STATUS_UPDATE_INTERVAL_MS) with the current
    // frame's readable signals — separate from onNudge, which only fires on
    // rare sustained-threshold events. This is what keeps the "Live
    // Coaching" panel showing *something* continuously instead of sitting
    // empty between nudges.
    this.onStatus = onStatus || (() => {});
    this.videoEl = null;
    this.landmarker = null;
    this.sampleTimer = null;
    this.summaryTimer = null;
    this.running = false;

    this.baselineBBox = null;
    this.blinkTimestamps = [];
    this.wasEyeClosed = false;
    this.gazeAwaySinceMs = null;
    this.postureDriftStreak = 0;
    this.lastGazeNudgeAtMs = 0;
    this.lastPostureNudgeAtMs = 0;
    this.lastStatusEmitAtMs = 0;

    this.window = emptyWindow();
  }

  async start(videoEl) {
    if (this.running) return;
    this.videoEl = videoEl;
    this.landmarker = await getFaceLandmarker();
    if (!this.videoEl) return; // stop() may have been called while awaiting the model
    this.running = true;
    this.window = emptyWindow();
    this.summaryTimer = setInterval(() => this._flushSummary(), C.SUMMARY_WINDOW_MS);
    this.sampleTimer = setInterval(() => this._sample(), C.SAMPLE_INTERVAL_MS);
  }

  stop() {
    this.running = false;
    if (this.sampleTimer) clearInterval(this.sampleTimer);
    if (this.summaryTimer) clearInterval(this.summaryTimer);
    this.sampleTimer = null;
    this.summaryTimer = null;
    this.videoEl = null;
    this._flushSummary();
  }

  _blinkRateSubscore(nowMs) {
    const windowMs = C.BLINK_RATE_WINDOW_SECONDS * 1000;
    this.blinkTimestamps = this.blinkTimestamps.filter((ts) => nowMs - ts <= windowMs);
    const perMinute = (this.blinkTimestamps.length / C.BLINK_RATE_WINDOW_SECONDS) * 60;
    return Math.min(1, perMinute / C.BLINK_RATE_HIGH_PER_MINUTE);
  }

  _trackBlink(eyesClosed, nowMs) {
    if (eyesClosed && !this.wasEyeClosed) {
      this.blinkTimestamps.push(nowMs);
    }
    this.wasEyeClosed = eyesClosed;
  }

  _trackPosture(bbox) {
    if (!this.baselineBBox) {
      this.baselineBBox = bbox;
      return false;
    }
    const centerDrift = Math.hypot(bbox.centerX - this.baselineBBox.centerX, bbox.centerY - this.baselineBBox.centerY);
    const sizeDrift = Math.abs(bbox.width - this.baselineBBox.width) / (this.baselineBBox.width || 1e-6);
    const flagged = centerDrift > C.POSTURE_CENTER_DRIFT_RATIO || sizeDrift > C.POSTURE_SIZE_DRIFT_RATIO;
    this.postureDriftStreak = flagged ? this.postureDriftStreak + 1 : 0;
    return flagged;
  }

  _maybeNudge({ eyeContact, postureFlagged, nowMs }) {
    if (!eyeContact) {
      if (this.gazeAwaySinceMs === null) this.gazeAwaySinceMs = nowMs;
      const awayForMs = nowMs - this.gazeAwaySinceMs;
      if (
        awayForMs >= C.GAZE_AWAY_SUSTAINED_SECONDS * 1000 &&
        nowMs - this.lastGazeNudgeAtMs >= C.GAZE_NUDGE_COOLDOWN_SECONDS * 1000
      ) {
        this.lastGazeNudgeAtMs = nowMs;
        this.onNudge({ issue: 'gaze_away', detail: 'Try to maintain eye contact with the camera.' });
      }
    } else {
      this.gazeAwaySinceMs = null;
    }

    if (
      postureFlagged &&
      this.postureDriftStreak >= C.POSTURE_SUSTAINED_FRAMES &&
      nowMs - this.lastPostureNudgeAtMs >= C.POSTURE_NUDGE_COOLDOWN_SECONDS * 1000
    ) {
      this.lastPostureNudgeAtMs = nowMs;
      this.onNudge({ issue: 'posture_drift', detail: 'Adjust your position to stay centered in frame.' });
    }
  }

  _sample() {
    if (!this.running || !this.videoEl || this.videoEl.readyState < 2) return;

    let result;
    try {
      result = this.landmarker.detectForVideo(this.videoEl, performance.now());
    } catch {
      return;
    }
    const landmarks = result?.faceLandmarks?.[0];
    const blendshapes = result?.faceBlendshapes?.[0]?.categories;
    const nowMs = Date.now();

    if (!landmarks || !blendshapes) {
      // No face in frame — without this, returning silently here left the
      // last-seen status frozen on screen (still showing an expression/eye
      // contact read after the user stepped out of frame). Also resets the
      // gaze-away/posture-drift streaks so stepping back into frame doesn't
      // immediately fire a stale nudge.
      this.gazeAwaySinceMs = null;
      this.postureDriftStreak = 0;
      if (nowMs - this.lastStatusEmitAtMs >= C.STATUS_UPDATE_INTERVAL_MS) {
        this.lastStatusEmitAtMs = nowMs;
        this.onStatus({ faceDetected: false });
      }
      return;
    }
    const blinkScore = (blendshapeScore(blendshapes, 'eyeBlinkLeft') + blendshapeScore(blendshapes, 'eyeBlinkRight')) / 2;
    const smileScore = (blendshapeScore(blendshapes, 'mouthSmileLeft') + blendshapeScore(blendshapes, 'mouthSmileRight')) / 2;
    const browTension =
      (blendshapeScore(blendshapes, 'browDownLeft') +
        blendshapeScore(blendshapes, 'browDownRight') +
        blendshapeScore(blendshapes, 'browInnerUp')) /
      3;
    const eyesClosed = blinkScore > C.EYE_BLINK_THRESHOLD;
    const yawDeg = estimateYawDegrees(landmarks);
    const eyeContact = Math.abs(yawDeg) <= C.EYE_CONTACT_YAW_THRESHOLD_DEG;
    const bbox = faceBoundingBox(landmarks);

    this._trackBlink(eyesClosed, nowMs);
    const postureFlagged = this._trackPosture(bbox);

    const blinkRateSubscore = this._blinkRateSubscore(nowMs);
    const browSubscore = Math.min(1, browTension);
    const gazeAversionSubscore = eyeContact ? 0 : 1;
    const nervousnessScore =
      blinkRateSubscore * C.NERVOUSNESS_WEIGHT_BLINK_RATE +
      browSubscore * C.NERVOUSNESS_WEIGHT_BROW_TENSION +
      gazeAversionSubscore * C.NERVOUSNESS_WEIGHT_GAZE_AVERSION;

    const smiling = smileScore > C.SMILE_THRESHOLD;
    const browTense = browTension > C.BROW_TENSION_THRESHOLD;
    const expression = classifyExpression({ smileScore, browTension, eyeContact });

    if (nowMs - this.lastStatusEmitAtMs >= C.STATUS_UPDATE_INTERVAL_MS) {
      this.lastStatusEmitAtMs = nowMs;
      this.onStatus({ faceDetected: true, expression, smiling, eyeContact, eyesClosed, browTense, postureFlagged });
    }

    this.window.frames += 1;
    if (eyeContact) this.window.eyeContactFrames += 1;
    if (eyesClosed) this.window.eyesClosedFrames += 1;
    this.window.nervousnessSum += nervousnessScore;
    this.window.blinkRateSum += blinkRateSubscore;
    this.window.browTensionSum += browSubscore;
    this.window.expressionCounts[expression] += 1;
    if (postureFlagged) this.window.postureFlagCount += 1;

    // Nudges are always computed regardless of mode (cheap, local, and the
    // aggregated data feeds the report either way) — the caller decides
    // whether to surface onNudge's output in the UI (tutor mode only).
    this._maybeNudge({ eyeContact, postureFlagged, nowMs });
  }

  _flushSummary() {
    const { frames } = this.window;
    if (frames === 0) {
      this.window = emptyWindow();
      return;
    }
    const expressionDistribution = Object.fromEntries(
      C.EXPRESSIONS.map((expression) => [expression, this.window.expressionCounts[expression] / frames])
    );
    const dominantExpression = C.EXPRESSIONS.reduce((best, expression) =>
      expressionDistribution[expression] > expressionDistribution[best] ? expression : best
    , C.EXPRESSIONS[0]);

    this.onSummary({
      window_start: this.window.windowStart / 1000,
      window_end: Date.now() / 1000,
      frames_sampled: frames,
      eye_contact_ratio: this.window.eyeContactFrames / frames,
      eyes_closed_ratio: this.window.eyesClosedFrames / frames,
      dominant_expression: dominantExpression,
      expression_distribution: expressionDistribution,
      nervousness_score: this.window.nervousnessSum / frames,
      nervousness_subscores: {
        blink_rate: this.window.blinkRateSum / frames,
        brow_tension: this.window.browTensionSum / frames,
        gaze_aversion: 1 - this.window.eyeContactFrames / frames,
      },
      posture_flag_count: this.window.postureFlagCount,
    });

    this.window = emptyWindow();
  }
}
