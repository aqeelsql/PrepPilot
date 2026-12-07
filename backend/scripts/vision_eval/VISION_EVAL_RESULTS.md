# Vision Evaluation — Latest Results

Full run: [20261207-133338](reports/vision_eval/20261207-133338)

## Vision Module Evaluation

We evaluated PrepPilot's browser-side vision module (MediaPipe FaceLandmarker — a pretrained, third-party model — plus PrepPilot's own threshold heuristics) against real labelled image sets, at the app's real, unmodified thresholds. Smile detection reached 93.9% accuracy; eyes-closed detection reached 90.7% accuracy (face detection missed 50 of 200 closed-eye photos specifically — a real, noteworthy gap worth a closer look, not a bug in this harness).

A head-pose accuracy check (Part B) and an eye-contact/gaze check could not be run: no small, directly-labelled, non-registration-required dataset for either could be reached from this environment (see summary.md) — reported as skipped rather than approximated.

An end-to-end integrity check drove the real frontend (Chrome's fake camera, real backend, real database) through 3 short test sessions: of the 2 that produced data, the largest numeric difference between what the frontend sent and what the backend's own aggregation ended up storing was 0.0000 — the pipeline reproduces its own math exactly. 1 of the 3 sessions sent no vision-summary data at all (likely the fake-camera stream not being ready in time) and is excluded from this comparison, not silently counted as a perfect match.

These numbers describe a pretrained third-party model applied to public photographs, not spontaneous interview webcam video, and do not benchmark the nervousness heuristic (no public ground truth exists for it).

| Metric | Result |
|---|---|
| Smile accuracy | 93.9% |
| Eyes-closed accuracy | 90.7% |
| Head pose (Part B) | SKIPPED |
| Eye contact (gaze) | SKIPPED |
