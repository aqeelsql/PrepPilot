"""
Every scoring threshold and weight in one place (backend side). All are
starting values to tune against real recordings — see the dev scoring
breakdown in the report ("How this score was calculated").

Nothing here is a trained model: each score is a named, explainable formula
over measurements, and an unavailable input is null, never a default.
"""

# ---- speech: word lists (shared by live nudges and scoring) ---------------
FILLER_WORDS = frozenset({
    "um", "umm", "uh", "uhh", "erm", "hmm", "hm",
    "ah", "er", "err", "mm", "mmm", "huh",
    "like", "basically", "actually", "literally",
})
FILLER_PHRASES = frozenset({"you know", "i mean", "sort of", "kind of", "so yeah"})
# Hedges are counted separately from fillers; none of these overlap the
# filler lists, so no phrase is ever counted twice.
HEDGE_PHRASES = (
    "i might be wrong",
    "i don't know",
    "not sure",
    "i think",
    "i guess",
    "maybe",
    "probably",
)
# Whole-answer non-answers (after normalisation), in addition to < NON_ANSWER_MAX_WORDS words.
NON_ANSWER_PHRASES = frozenset({
    "i don't know", "i dont know", "i do not know", "no idea", "pass", "skip",
    "i'm not sure", "im not sure", "not sure", "i have no idea",
})
NON_ANSWER_MAX_WORDS = 4  # fewer than 5 words is a non-answer

# ---- speech: measurement rules --------------------------------------------
LONG_PAUSE_S = 2.0  # one threshold for the live nudge and for scoring
MIN_WORDS_FOR_RATES = 10  # pace / filler / hedge / pause rates need this many words
MIN_SECONDS_FOR_PACE = 5.0
MIN_VOICED_SECONDS_FOR_VOCAL = 2.0
PACE_WPM_LOW = 110  # also the live pace-nudge range
PACE_WPM_HIGH = 160
TONE_MONOTONE_ST = 1.0  # pitch std (semitones) below this reads "monotone"
TONE_EXPRESSIVE_ST = 4.0  # above this reads "expressive"

# ---- per-answer component curves (see shared/scoring.py helpers) ----------
PACE_TRAP = (70, PACE_WPM_LOW, PACE_WPM_HIGH, 200)  # trap(wpm, a, b, c, d)
FILLER_RATE_GOOD_BAD = (1.0, 10.0)  # fillers per 100 words
PAUSE_RATE_GOOD_BAD = (0.0, 3.0)  # long pauses per speaking minute
VOCAL_PITCH_ST_LO_HI = (1.0, 3.0)
VOCAL_ENERGY_CV_LO_HI = (0.15, 0.50)
VOCAL_PITCH_WEIGHT = 0.7
VOCAL_ENERGY_WEIGHT = 0.3
# Retuned against ~30 real scored answers (2026-12): with the original
# (-45,-30) bar, every laptop-mic recording already cleared -30dBFS, so
# s_loud scored ~100 for everyone (observed avg 99.9/100). -18dBFS is close
# to the loudest observed sample; -38 gives real headroom below the median
# (~-26dBFS) so loudness actually varies the score again.
LOUDNESS_DBFS_LO_HI = (-38.0, -18.0)
LATENCY_GOOD_BAD_S = (3.0, 10.0)
# 0.5 (not 1.0): one real hedge in ~100 words is no longer automatically a
# perfect score, while a genuinely hedge-free answer still maxes out.
HEDGE_RATE_GOOD_BAD = (0.5, 5.0)  # hedges per 100 words
LENGTH_TRAP = (15, 40, 220, 400)  # words
# Retuned against real data: a webcam-facing candidate's measured ratio sat
# at 0.83-0.96 almost regardless of actual attentiveness (0.80 was too easy a
# bar, observed avg ~96/100). 0.95 is near the top of what was actually
# observed; 0.55 gives room for genuine distraction to show up.
EYE_RATIO_LO_HI = (0.55, 0.95)  # 100% eye contact is unnatural; 95% is full marks
CALM_BLINK_WEIGHT = 0.35  # gaze aversion deliberately excluded (already in S_eye)
CALM_BROW_WEIGHT = 0.40
# Retuned: 6 drifts/min (one every 10s) was so lenient nobody in real data
# came close to losing points (observed avg ~94/100, p90 was 1.6/min). 2/min
# still forgives occasional repositioning but penalises real restlessness.
POSTURE_FLAGS_PER_MIN_GOOD_BAD = (0.0, 2.0)

# ---- combined scores (each set must sum to 1.0; asserted in tests) --------
CONTENT_WEIGHTS = {"relevance": 0.40, "correctness": 0.35, "completeness": 0.25}
OFF_TOPIC_CONTENT_CAP = 25  # off_topic or relevance <= 1 => Content <= this
# Overall for a gated answer (content_zero / off_topic / non_answer — see
# score_answer). Communication/Confidence are unaffected and stay visible.
GATED_OVERALL_VALUE = 0.0

COMMUNICATION_WEIGHTS = {
    "s_fill": 0.20,
    "s_pause": 0.15,
    "s_pace": 0.15,
    "s_vocal": 0.15,
    "s_clarity": 0.25,
    "s_len": 0.10,
}
CONFIDENCE_WEIGHTS = {
    "s_eye": 0.20,
    "s_calm": 0.15,
    "s_post": 0.10,
    "s_fill": 0.15,
    "s_pause": 0.10,
    "s_lat": 0.10,
    "s_hedge": 0.10,
    "s_loud": 0.10,
}
OVERALL_WEIGHTS = {"content": 0.45, "communication": 0.30, "confidence": 0.25}

# A combined score whose available inputs carry less than this share of its
# weight is null ("insufficient data").
MIN_COVERAGE = 0.5

# ---- session-level / insights --------------------------------------------
# Std of per-answer Confidence within a session, in points.
CONFIDENCE_VARIATION_GOOD_MAX = 8.0
CONFIDENCE_VARIATION_IMPROVING_MAX = 15.0
MIN_EVALUATED_ANSWERS_FOR_SUMMARY = 2
# Insights "Looking Away": looked-away episodes per camera-tracked answer.
LOOK_AWAY_PER_ANSWER_GOOD_MAX = 1.0
LOOK_AWAY_PER_ANSWER_IMPROVING_MAX = 3.0
WEAK_COMPONENT_THRESHOLD = 60  # session-mean component below this is a weak area
CRITICAL_COMPONENT_THRESHOLD = 40

# ---- evaluation lifecycle --------------------------------------------------
# A "pending" evaluation older than this was lost (e.g. server restart) and
# is marked failed so the report stops showing "Evaluating...".
EVALUATION_STALE_S = 120.0
