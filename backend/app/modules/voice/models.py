# No Pydantic models — this module's outputs are plain dicts, matching the
# pattern used across the other modules (see user/models.py for why).
#
# Live feedback event (Track 1, tutor mode only, pushed over the existing
# /api/interview/live-transcript WebSocket alongside "transcript" messages):
#   {"type": "live_feedback", "issue": "pause"|"pace_fast"|"pace_slow"|
#    "filler_word"|"tone", "detail": str}
#
# Batch analysis results (Track 2, both modes, produced by batch_analyzer.py,
# stored as the answer document's `metrics` and scored by shared/scoring.py):
#   transcript_metrics(): {"word_count", "non_answer", "filler_count",
#    "filler_rate", "hedge_count", "hedge_rate", "long_pause_count",
#    "pause_rate", "speaking_s", "wpm", "wpm_source", "first_word_start_s"}
#   audio_metrics(): {"voiced_s", "pitch_st" (semitones), "energy_cv",
#    "loudness_dbfs", "tone": "monotone"|"balanced"|"expressive"|"unknown"}
# Rates are per 100 words (fillers, hedges) or per speaking minute (pauses);
# anything unmeasurable is None. The old fluency_score was retired.
