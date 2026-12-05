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
// "Eye contact" requires both a real 3D head pose facing the camera and the
// eyes themselves looking at it (eyeLook* blendshapes), and
// "posture" is a face-bounding-box proxy, not true body posture (that would
// need PoseLandmarker, out of scope here) — see visionConstants.js.
// Nervousness is an inspectable weighted heuristic (sub-scores are always
// returned alongside the combined estimate), never presented as a
// diagnosis.

import { FaceLandmarker, FilesetResolver } from '@mediapipe/tasks-vision';
import * as C from './visionConstants';
import { blendshapeScore, estimateYawDegrees, eyeGaze, faceBoundingBox, headPoseDegrees } from './landmarkGeometry';

// Loaded once per browser tab and reused across interview sessions/questions
// — the model asset is a few MB, no reason to refetch/reinitialize it for
// every recording. Cached per delegate ('GPU' | 'CPU') so a CPU fallback
// (see _recoverWithCpuDelegate below) doesn't disturb the default GPU
// instance other trackers in the same tab are using.
const landmarkerPromises = {};
const getFaceLandmarker = (delegate = 'GPU') => {
  if (!landmarkerPromises[delegate]) {
    landmarkerPromises[delegate] = FilesetResolver.forVisionTasks(C.WASM_ASSET_PATH).then((filesetResolver) =>
      FaceLandmarker.createFromOptions(filesetResolver, {
        baseOptions: { modelAssetPath: C.MODEL_ASSET_PATH, delegate },
        runningMode: 'VIDEO',
        outputFaceBlendshapes: true,
        outputFacialTransformationMatrixes: true,
        numFaces: 1,
      })
    );
  }
  return landmarkerPromises[delegate];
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

const isEyeContact = (head, gaze) =>
  Math.abs(head.yaw) <= C.HEAD_YAW_MAX_DEG &&
  Math.abs(head.pitch) <= C.HEAD_PITCH_MAX_DEG &&
  Math.abs(gaze.horizontal) <= C.GAZE_HORIZONTAL_MAX &&
  gaze.up <= C.GAZE_UP_MAX &&
  gaze.down <= C.GAZE_DOWN_MAX;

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

const EPISODE_TYPES = Object.keys(C.EPISODE_MIN_MS);
const emptyEvents = () => Object.fromEntries(EPISODE_TYPES.map((type) => [type, { count: 0, total_ms: 0 }]));

// Everything since the current question was shown, sent with that answer's
// submission so each answer is scored on its own camera data.
const emptyAnswer = () => ({
  ...emptyWindow(),
  startedAt: Date.now(),
  faceLostFrames: 0,
  events: emptyEvents(),
});

const addFrame = (acc, { eyeContact, eyesClosed, nervousnessScore, blinkRateSubscore, browSubscore, expression, driftOnset }) => {
  acc.frames += 1;
  if (eyeContact) acc.eyeContactFrames += 1;
  if (eyesClosed) acc.eyesClosedFrames += 1;
  acc.nervousnessSum += nervousnessScore;
  acc.blinkRateSum += blinkRateSubscore;
  acc.browTensionSum += browSubscore;
  acc.expressionCounts[expression] += 1;
  // One count per sustained drift, not per drifted frame: counting frames
  // made a 3 s lean cost ~80 posture points at ~7 fps.
  if (driftOnset) acc.postureFlagCount += 1;
};

const expressionShares = (acc) =>
  Object.fromEntries(C.EXPRESSIONS.map((expression) => [expression, acc.expressionCounts[expression] / acc.frames]));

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
    this.lastEyeContact = true;
    this.gazeAwaySinceMs = null;
    this.postureDriftStreak = 0;
    this.lastGazeNudgeAtMs = 0;
    this.lastPostureNudgeAtMs = 0;
    this.lastStatusEmitAtMs = 0;

    this.window = emptyWindow();
    this.answer = emptyAnswer();
    this.openEpisodes = {}; // type -> start ms of a condition currently holding

    // detectForVideo() can throw every call on some GPU/driver/VM
    // combinations (WebGL context unavailable or lost) — see _sample() and
    // _recoverWithCpuDelegate(). Tracked so a run of failures is logged
    // once and recovered from, instead of silently producing zero vision
    // data (and "camera not used" on the report) for the whole interview.
    this.consecutiveDetectFailures = 0;
    this.warnedDetectFailure = false;
    this.cpuFallbackAttempted = false;
    this.recoveringDelegate = false;
  }

  // Swaps in a CPU-delegate FaceLandmarker instance, tried once per session
  // after GPU_FAILURE_CPU_FALLBACK_AFTER consecutive detect failures (see
  // _sample()). CPU is slower but far more consistently available than the
  // GPU delegate, which can fail to produce a working WebGL context on some
  // hardware/drivers/VMs while still loading the model successfully.
  async _recoverWithCpuDelegate() {
    this.recoveringDelegate = true;
    console.warn('[Vision] Repeated detection failures on the GPU delegate — retrying with the CPU delegate.');
    try {
      const landmarker = await getFaceLandmarker('CPU');
      if (!this.running) return; // stop() may have been called while awaiting
      this.landmarker = landmarker;
      this.consecutiveDetectFailures = 0;
    } catch (error) {
      console.warn('[Vision] CPU delegate fallback also failed to load — vision tracking stays disabled for this session:', error);
    } finally {
      this.recoveringDelegate = false;
    }
  }

  async start(videoEl) {
    if (this.running) return;
    this.videoEl = videoEl;
    this.landmarker = await getFaceLandmarker();
    if (!this.videoEl) return; // stop() may have been called while awaiting the model
    this.running = true;
    this.window = emptyWindow();
    this.answer = emptyAnswer();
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
    // Resolves once the final window's POST settles (or immediately when
    // there's nothing to send), so the caller can wait for it before ending
    // the interview — otherwise the backend scores without the last window.
    return Promise.resolve(this._flushSummary());
  }

  // Starts a new per-answer tally (call when a new question is shown).
  markAnswerBoundary() {
    this.takeAnswerSummary(null);
  }

  // Per-answer summary for the answer being submitted, then starts a fresh
  // tally. Episodes still open are closed here (and reopened, so anything
  // that continues belongs to the next answer). null when no face was seen
  // at all — the backend then scores the answer without camera data.
  takeAnswerSummary(questionIndex) {
    const nowMs = Date.now();
    for (const type of Object.keys(this.openEpisodes)) {
      this._closeEpisode(type, nowMs);
      this.openEpisodes[type] = nowMs;
    }
    const answer = this.answer;
    this.answer = emptyAnswer();
    const { frames } = answer;
    if (!frames) return null;
    return {
      question_index: questionIndex,
      duration_ms: nowMs - answer.startedAt,
      frames_sampled: frames,
      face_visible_ratio: frames / (frames + answer.faceLostFrames),
      eye_contact_ratio: answer.eyeContactFrames / frames,
      eyes_closed_ratio: answer.eyesClosedFrames / frames,
      nervousness_score: answer.nervousnessSum / frames,
      nervousness_subscores: {
        blink_rate: answer.blinkRateSum / frames,
        brow_tension: answer.browTensionSum / frames,
        gaze_aversion: 1 - answer.eyeContactFrames / frames,
      },
      expression_distribution: expressionShares(answer),
      posture_drift_count: answer.postureFlagCount,
      events: answer.events,
    };
  }

  _setEpisode(type, active, nowMs) {
    const open = this.openEpisodes[type] !== undefined;
    if (active && !open) this.openEpisodes[type] = nowMs;
    if (!active && open) this._closeEpisode(type, nowMs);
  }

  _closeEpisode(type, nowMs) {
    const durationMs = nowMs - this.openEpisodes[type];
    delete this.openEpisodes[type];
    if (durationMs >= C.EPISODE_MIN_MS[type]) {
      this.answer.events[type].count += 1;
      this.answer.events[type].total_ms += durationMs;
    }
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
        this.onNudge({ issue: 'gaze_away', detail: 'Maintain eye contact: look at the camera.' });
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
      this.consecutiveDetectFailures = 0;
    } catch (error) {
      // Was a bare `catch { return; }` — every single failed sample was
      // fully silent, so a GPU-delegate failure (common on some
      // hardware/VMs) produced zero vision data for the whole interview
      // with no sign anywhere that anything was wrong, including no "No
      // face detected" warning (that also needs a successful detect call).
      this.consecutiveDetectFailures += 1;
      if (!this.warnedDetectFailure) {
        this.warnedDetectFailure = true;
        console.warn('[Vision] FaceLandmarker.detectForVideo failed — the camera preview may look fine while no vision data is being captured:', error);
      }
      if (this.consecutiveDetectFailures >= C.GPU_FAILURE_CPU_FALLBACK_AFTER && !this.cpuFallbackAttempted && !this.recoveringDelegate) {
        this.cpuFallbackAttempted = true;
        this._recoverWithCpuDelegate();
      }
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
      this.answer.faceLostFrames += 1;
      this._setEpisode('face_lost', true, nowMs);
      this._setEpisode('gaze_away', false, nowMs);
      this._setEpisode('posture_drift', false, nowMs);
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
    const head = headPoseDegrees(result.facialTransformationMatrixes?.[0]) || { yaw: estimateYawDegrees(landmarks), pitch: 0 };
    // Closed eyes have no gaze (and a blink spikes eyeLookDown), so hold
    // the last reading through a blink instead of flickering to "away".
    const eyeContact = eyesClosed ? this.lastEyeContact : isEyeContact(head, eyeGaze(blendshapes));
    this.lastEyeContact = eyeContact;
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

    const frame = {
      eyeContact,
      eyesClosed,
      nervousnessScore,
      blinkRateSubscore,
      browSubscore,
      expression,
      driftOnset: postureFlagged && this.postureDriftStreak === C.POSTURE_SUSTAINED_FRAMES,
    };
    addFrame(this.window, frame);
    addFrame(this.answer, frame);
    this._setEpisode('face_lost', false, nowMs);
    this._setEpisode('gaze_away', !eyeContact, nowMs);
    this._setEpisode('posture_drift', postureFlagged, nowMs);

    // Nudges are always computed regardless of mode (cheap, local, and the
    // aggregated data feeds the report either way) — the caller decides
    // whether to surface onNudge's output in the UI (tutor mode only).
    this._maybeNudge({ eyeContact, postureFlagged, nowMs });
  }

  _flushSummary() {
    const { frames } = this.window;
    if (frames === 0) {
      this.window = emptyWindow();
      return undefined;
    }
    const expressionDistribution = expressionShares(this.window);
    const dominantExpression = C.EXPRESSIONS.reduce((best, expression) =>
      expressionDistribution[expression] > expressionDistribution[best] ? expression : best
    , C.EXPRESSIONS[0]);

    const summary = {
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
    };

    this.window = emptyWindow();
    return this.onSummary(summary);
  }
}
