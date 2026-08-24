# No Pydantic models — this module's outputs are plain dicts, matching the
# pattern used across the other modules (see user/models.py for why).
#
# Live feedback event (Track 1, tutor mode only, pushed over the existing
# /api/interview/live-transcript WebSocket alongside "transcript" messages):
#   {"type": "live_feedback", "issue": "pause"|"pace_fast"|"pace_slow"|
#    "filler_word"|"tone", "detail": str}
#
# Batch analysis result (Track 2, both modes, produced by batch_analyzer.py
# and merged into the answer document by interview.service._record_answer):
#   {"fluency_score": int, "tone": "monotone"|"balanced"|"expressive"|
#    "unknown", "pitch_variation": float, "energy_variation": float,
#    "filler_word_count": int}
