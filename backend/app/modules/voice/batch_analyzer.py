"""
Track 2 — batch analysis, runs once per answer, for BOTH tutor and mock
modes, regardless of what Track 1 did live. Uses librosa (this is the right
place for it — one full-file pass, not repeated small-chunk calls).

`tone`/`pitch_variation`/`energy_variation` are heuristic labels/numbers off
pitch and energy variability, same caveat as live_tracker.py: not a trained
emotion or confidence model, just thresholds on signal variance.
"""

import librosa
import numpy as np

from .live_tracker import FILLER_PHRASES, FILLER_WORDS, PACE_WPM_HIGH, PACE_WPM_LOW, PAUSE_THRESHOLD_SECONDS, PITCH_SAMPLE_RATE, _normalize_word

# ---- tunable thresholds (tune after testing with real recordings) --------

PITCH_FMIN_HZ = 65.0  # ~C2, low end of typical speaking voice
PITCH_FMAX_HZ = 1047.0  # ~C6

FLUENCY_BASE_SCORE = 90
FLUENCY_FILLER_PENALTY_PER_WORD = 2
FLUENCY_FILLER_PENALTY_CAP = 20
FLUENCY_PAUSE_PENALTY_PER_PAUSE = 4
FLUENCY_PAUSE_PENALTY_CAP = 20
FLUENCY_PACE_PENALTY = 10  # flat penalty when the answer's average pace is outside PACE_WPM_LOW..HIGH

PITCH_VARIATION_LOW_HZ = 15.0  # below this std => "monotone"
PITCH_VARIATION_HIGH_HZ = 60.0  # above this std => "expressive"


def _count_filler_words(words):
    count = 0
    pending = None
    for w in words:
        normalized = _normalize_word(w.get("word"))
        if not normalized:
            continue
        if normalized in FILLER_WORDS:
            count += 1
        elif pending and f"{pending} {normalized}" in FILLER_PHRASES:
            count += 1
        pending = normalized
    return count


def _count_long_pauses(words):
    count = 0
    last_end = None
    for w in words:
        start, end = w.get("start"), w.get("end")
        if start is None or end is None:
            continue
        if last_end is not None and (start - last_end) >= PAUSE_THRESHOLD_SECONDS:
            count += 1
        last_end = end
    return count


def _average_wpm(words):
    timed = [w for w in words if w.get("start") is not None and w.get("end") is not None]
    if len(timed) < 2:
        return None
    span = timed[-1]["end"] - timed[0]["start"]
    if span <= 0:
        return None
    return len(timed) / (span / 60.0)


def _classify_tone(pitch_std):
    if pitch_std is None:
        return "unknown"
    if pitch_std < PITCH_VARIATION_LOW_HZ:
        return "monotone"
    if pitch_std > PITCH_VARIATION_HIGH_HZ:
        return "expressive"
    return "balanced"


def _pcm_to_waveform(pcm_bytes):
    """
    Raw 16-bit PCM mono @ PITCH_SAMPLE_RATE, the exact same bytes already
    streamed to Deepgram and to LivePitchTracker.feed() during the live
    answer (see websocket.py) — no decode step, no ffmpeg, no format
    detection. Same int16->float32 conversion LivePitchTracker already uses.
    """
    return np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32768.0


def analyze_answer(pcm_bytes, words):
    """
    pcm_bytes: raw 16-bit PCM mono audio at PITCH_SAMPLE_RATE (16kHz),
    buffered during the live answer by voice/websocket.py and handed off via
    voice/pcm_store.py — the same signal Track 1's LivePitchTracker already
    consumes, just the whole answer instead of small rolling windows.
    words: Deepgram word-timestamp list from the same STT call
    interview.service already makes for this answer (may be empty/None if
    STT failed — pitch/energy still get computed from the audio either way).

    Returns {"fluency_score": int, "tone": str, "pitch_variation": float,
    "energy_variation": float, "filler_word_count": int, "wpm": float|None}.
    `wpm` is the answer's real average speaking pace (from Deepgram word
    timestamps) — added so callers can replace the old random speechPace
    placeholder with a genuine measurement instead of inventing a new
    "estimated" field on top of an already-real signal.
    """
    words = words or []

    y = _pcm_to_waveform(pcm_bytes)
    sr = PITCH_SAMPLE_RATE

    pitches, _voiced_flag, voiced_prob = librosa.pyin(y, fmin=PITCH_FMIN_HZ, fmax=PITCH_FMAX_HZ, sr=sr)
    voiced_pitches = pitches[~np.isnan(pitches)]
    pitch_std = float(np.std(voiced_pitches)) if voiced_pitches.size else None

    rms = librosa.feature.rms(y=y)[0]
    energy_std = float(np.std(rms)) if rms.size else 0.0

    filler_word_count = _count_filler_words(words)
    long_pause_count = _count_long_pauses(words)
    avg_wpm = _average_wpm(words)

    filler_penalty = min(filler_word_count * FLUENCY_FILLER_PENALTY_PER_WORD, FLUENCY_FILLER_PENALTY_CAP)
    pause_penalty = min(long_pause_count * FLUENCY_PAUSE_PENALTY_PER_PAUSE, FLUENCY_PAUSE_PENALTY_CAP)
    pace_penalty = FLUENCY_PACE_PENALTY if avg_wpm is not None and not (PACE_WPM_LOW <= avg_wpm <= PACE_WPM_HIGH) else 0
    fluency_score = max(0, min(100, FLUENCY_BASE_SCORE - filler_penalty - pause_penalty - pace_penalty))

    return {
        "fluency_score": fluency_score,
        "tone": _classify_tone(pitch_std),
        "pitch_variation": round(pitch_std, 1) if pitch_std is not None else 0.0,
        "energy_variation": round(energy_std, 4),
        "filler_word_count": filler_word_count,
        "wpm": round(avg_wpm) if avg_wpm is not None else None,
    }
