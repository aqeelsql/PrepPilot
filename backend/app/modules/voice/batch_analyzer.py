"""
Track 2 — batch analysis, runs once per answer, for BOTH tutor and mock
modes, regardless of what Track 1 did live. Produces raw measurements only;
shared/scoring.py turns them into scores.

Split in two so a missing piece only nulls what depends on it:
- transcript_metrics(): from Deepgram's words + timestamps (or plain text
  when only a transcript exists) — fillers, hedges, pauses, pace, latency.
- audio_metrics(): from the raw PCM buffered during the live answer —
  pitch variation (semitones), energy variation, loudness. Uses librosa (one
  full-file pass, not repeated small-chunk calls).

Heuristic measurements, not a trained emotion or confidence model.
"""

import math

import librosa
import numpy as np

from ...shared import scoring_constants as K
from .live_tracker import PITCH_SAMPLE_RATE, _normalize_word

PITCH_FMIN_HZ = 65.0  # ~C2, low end of typical speaking voice
PITCH_FMAX_HZ = 1047.0  # ~C6
# librosa.pyin / feature.rms defaults: frame 2048, hop 512 — the same hop, so
# their frames line up and the voiced mask can select RMS frames too.
FRAME_HOP = 512
_HEDGES = [tuple(phrase.split()) for phrase in sorted(K.HEDGE_PHRASES, key=lambda p: -len(p.split()))]


def _tokens(words, text):
    if words:
        return [token for token in (_normalize_word(w.get("word")) for w in words) if token]
    return [token for token in (_normalize_word(raw) for raw in (text or "").split()) if token]


def _count_fillers(tokens):
    count = 0
    previous = None
    for token in tokens:
        if token in K.FILLER_WORDS:
            count += 1
        elif previous and f"{previous} {token}" in K.FILLER_PHRASES:
            count += 1
        previous = token
    return count


def _count_hedges(tokens):
    """Non-overlapping matches, longest phrase first ("i might be wrong"
    before "i think")."""
    count, index = 0, 0
    while index < len(tokens):
        for phrase in _HEDGES:
            if tuple(tokens[index : index + len(phrase)]) == phrase:
                count += 1
                index += len(phrase)
                break
        else:
            index += 1
    return count


def is_non_answer(tokens):
    return len(tokens) <= K.NON_ANSWER_MAX_WORDS or " ".join(tokens) in K.NON_ANSWER_PHRASES


def transcript_metrics(words, text="", duration_s=None):
    """words: Deepgram [{"word","start","end"}] (may be empty when only a
    text transcript exists). duration_s: client-measured answer length, the
    WPM fallback when there are no timestamps."""
    timed = [w for w in (words or []) if w.get("start") is not None and w.get("end") is not None]
    tokens = _tokens(timed, text)
    word_count = len(tokens)

    speaking_s = gaps_s = None
    long_pauses = None
    first_word_start_s = None
    if len(timed) >= 2:
        span = timed[-1]["end"] - timed[0]["start"]
        gaps = [b["start"] - a["end"] for a, b in zip(timed, timed[1:])]
        long_gaps = [gap for gap in gaps if gap >= K.LONG_PAUSE_S]
        long_pauses = len(long_gaps)
        gaps_s = sum(long_gaps)
        # Speaking time excludes long pauses, which are scored on their own —
        # otherwise a pause would also drag the pace score down.
        speaking_s = max(span - gaps_s, 0.0) if span > 0 else None
        first_word_start_s = timed[0]["start"]
    elif timed:
        first_word_start_s = timed[0]["start"]

    wpm = None
    wpm_source = None
    if speaking_s and speaking_s >= K.MIN_SECONDS_FOR_PACE:
        wpm, wpm_source = word_count / (speaking_s / 60.0), "timestamps"
    elif not timed and duration_s and duration_s >= K.MIN_SECONDS_FOR_PACE:
        wpm, wpm_source = word_count / (duration_s / 60.0), "duration"

    fillers = _count_fillers(tokens)
    hedges = _count_hedges(tokens)
    per_100 = (lambda count: 100.0 * count / word_count) if word_count else (lambda count: None)
    return {
        "word_count": word_count,
        "non_answer": is_non_answer(tokens),
        "filler_count": fillers,
        "filler_rate": per_100(fillers),
        "hedge_count": hedges,
        "hedge_rate": per_100(hedges),
        "long_pause_count": long_pauses,
        "pause_rate": (long_pauses / (speaking_s / 60.0)) if long_pauses is not None and speaking_s else None,
        "speaking_s": speaking_s,
        "wpm": wpm,
        "wpm_source": wpm_source,
        "first_word_start_s": first_word_start_s,
    }


def _classify_tone(pitch_st):
    if pitch_st is None:
        return "unknown"
    if pitch_st < K.TONE_MONOTONE_ST:
        return "monotone"
    if pitch_st > K.TONE_EXPRESSIVE_ST:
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


def audio_metrics(pcm_bytes):
    """Pitch variation in semitones (fair across voices, unlike Hz), energy
    variation (coefficient of variation of RMS) and loudness (mean voiced
    RMS in dBFS), all over voiced frames only."""
    y = _pcm_to_waveform(pcm_bytes)
    sr = PITCH_SAMPLE_RATE

    f0, voiced_flag, _voiced_prob = librosa.pyin(y, fmin=PITCH_FMIN_HZ, fmax=PITCH_FMAX_HZ, sr=sr, hop_length=FRAME_HOP)
    voiced = voiced_flag & ~np.isnan(f0)
    voiced_s = float(voiced.sum()) * FRAME_HOP / sr

    pitch_st = None
    if voiced.sum() >= 2:
        f0_voiced = f0[voiced]
        pitch_st = float(np.std(12.0 * np.log2(f0_voiced / np.median(f0_voiced))))

    rms = librosa.feature.rms(y=y, hop_length=FRAME_HOP)[0]
    voiced_rms = rms[: len(voiced)][voiced[: len(rms)]]
    energy_cv = loudness_dbfs = None
    if voiced_rms.size:
        rms_mean = float(np.mean(voiced_rms))
        if rms_mean > 0:
            energy_cv = float(np.std(voiced_rms)) / rms_mean
            loudness_dbfs = 20.0 * math.log10(rms_mean)

    return {
        "voiced_s": round(voiced_s, 2),
        "pitch_st": round(pitch_st, 2) if pitch_st is not None else None,
        "energy_cv": round(energy_cv, 3) if energy_cv is not None else None,
        "loudness_dbfs": round(loudness_dbfs, 1) if loudness_dbfs is not None else None,
        "tone": _classify_tone(pitch_st),
    }
