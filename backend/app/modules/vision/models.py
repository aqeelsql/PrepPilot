# No Pydantic models — plain dicts, matching the pattern used across the
# other modules (see user/models.py for why).
#
# Inbound `vision_summary` (client -> server), POSTed periodically by the
# frontend's client-side MediaPipe FaceLandmarker tracking to
# POST /api/interview/{session_id}/vision-summary — see
# frontend/pages-src/lib/vision/visionSessionTracker.js for the producer:
#   {
#     "window_start": float (epoch seconds),
#     "window_end": float (epoch seconds),
#     "frames_sampled": int,
#     "eye_contact_ratio": float (0..1),
#     "eyes_closed_ratio": float (0..1),
#     "dominant_expression": "neutral"|"confident"|"nervous"|"stressed",
#     "expression_distribution": {"neutral": float, "confident": float,
#                                  "nervous": float, "stressed": float},  # ratios, sum ~1
#     "nervousness_score": float (0..1),
#     "nervousness_subscores": {"blink_rate": float, "brow_tension": float,
#                                "gaze_aversion": float},  # each 0..1
#     "posture_flag_count": int,
#   }
#
# Raw video/frames are never sent — only this aggregated-per-window summary.
#
# Per-session aggregate (what `service.get_session_aggregate` returns, and
# what `interview.service` merges into the session document / report):
#   {
#     "eyeContactScore": int (0..100),
#     "postureScore": int (0..100),
#     "emotionDistribution": {"neutral": int, "confident": int,
#                              "nervous": int, "stressed": int},  # percentages, sum ~100
#     "nervousnessScore": int (0..100),
#     "nervousnessSubscores": {"blink_rate": int, "brow_tension": int,
#                              "gaze_aversion": int},  # each 0..100
#     "windowCount": int,
#   }
#
# When no window was ever recorded (camera denied / never saw a face) there
# is no aggregate at all: interview.service writes these score fields as
# null with visionTracked = false — never a placeholder number.
