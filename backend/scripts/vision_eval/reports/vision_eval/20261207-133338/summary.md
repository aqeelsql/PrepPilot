# Vision Module Evaluation — Summary

Generated: 2026-12-07T13:36:33

## Provenance
- Main repo commit: `d8af5aa1a18a5d646391a3d1fc1290880d37fa15` (uncommitted changes present)
- FaceLandmarker model: `D:\FYP\PrepPilot-60\PrepPilot\frontend\public\models\face_landmarker.task`, SHA-256 `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff`, 3758596 bytes
- `@mediapipe/tasks-vision` version: 0.10.14 (pinned, matches the main repo's installed version)
- Seed: `42`

## A. Classification (at the app's real thresholds)
| Signal | Accuracy | Precision | Recall | F1 | ROC-AUC | 95% CI (accuracy) | Sample |
|---|---|---|---|---|---|---|---|
| Smile (SMILE_THRESHOLD) | 93.9% | 90.7% | 98.0% | 94.2% | 0.990 | [90.4%, 97.2%] | n=198 |
| Eyes closed (EYE_BLINK_THRESHOLD) | 90.7% | 100.0% | 81.3% | 89.7% | 0.995 | [86.0%, 94.7%] | n=150 |

No face found: smile 2/200, eyes-closed 50/200 (excluded from the metrics above, not scored as wrong — a missing measurement).

## B. Head pose (yaw/pitch)
**SKIPPED.** No small, directly degree-labelled, non-gated head-pose dataset could be reached: the only mirror of a classic benchmark (BIWI Kinect Head Pose) on the one host this environment can reach (Hugging Face) requires a deprecated dataset *script* (declined — that executes third-party code). Deriving yaw/pitch from a landmark-only set via solvePnP would be a second estimate layered on a pretrained model, not real ground truth, so it was not done.

## C. Posture-drift known-input test
Shift/scale a real face image by a *known* amount and check the REAL faceBoundingBox() output moves by a correlated amount (Spearman) — a sanity check on the geometry, not an accuracy claim (there is no independent ground truth for "true posture" here; see visionConstants.js's own note that this is a face-bbox proxy, not body posture).

- Shift (0/10/20% translate) vs. measured center drift: Spearman ρ = 0.943 (p=0.0000)
- Scale (0/10/20% zoom) vs. measured size drift: Spearman ρ = 0.191 (p=0.1554)

## D. Robustness (darkness x occlusion, smile signal)
| Darkness | Occlusion | Detection rate | Accuracy | n |
|---|---|---|---|---|
| 0.3 | 0.0 | 100.0% | 93.0% | 100/100 |
| 0.3 | 0.15 | 76.0% | 78.9% | 76/100 |
| 0.3 | 0.3 | 0.0% | N/A | 0/100 |
| 0.6 | 0.0 | 100.0% | 93.0% | 100/100 |
| 0.6 | 0.15 | 89.0% | 84.3% | 89/100 |
| 0.6 | 0.3 | 53.0% | 50.9% | 53/100 |
| 1.0 | 0.0 | 99.0% | 92.9% | 99/100 |
| 1.0 | 0.15 | 86.0% | 79.1% | 86/100 |
| 1.0 | 0.3 | 47.0% | 70.2% | 47/100 |

## E. Integrity (real frontend -> real backend)
| Video | Messages sent | Largest field diff | Field |
|---|---|---|---|
| test_0.y4m | 3 | 0.0 | None |
| test_1.y4m | 0 | None | None |
| test_2.y4m | 3 | 0.0 | None |

Comparison is at the persisted-aggregate level (the only vision data that survives past an in-memory per-session accumulator — see vision/repository.py) — every captured vision-summary POST is re-aggregated with the exact formula copied from vision/service.py's get_session_aggregate() and compared field-by-field against what the backend itself stored on the session document.

## F. Speed
Per-frame FaceLandmarker processing time (headless Chromium, CPU delegate): median 29.6 ms, p95 51.4 ms, n=400. At the app's ~6.7 fps sampling rate (SAMPLE_INTERVAL_MS=150), that leaves 120 ms of headroom per sample on this machine.

## Limits
- FaceLandmarker is a third-party, pretrained model — this evaluates PrepPilot's own threshold logic applied to it, not a model PrepPilot trained.
- The datasets are public photographs (CelebA, closed-open-eyes), not interview webcam video.
- Head yaw is a proxy for eye contact and cannot see the eyes looking away while the head faces the camera (the gaze dataset for that signal, Columbia Gaze, requires a registration request and was skipped, not evaluated).
- The nervousness score is a heuristic estimate with no public ground truth and is not benchmarked here.
- These subsets are small (100-200 images); the intervals above are correspondingly wide.
