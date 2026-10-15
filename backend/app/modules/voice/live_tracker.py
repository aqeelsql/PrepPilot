"""
Track 1 — live analysis, tutor mode only.

Pace/pause/filler-word detection runs purely off Deepgram's word-level
transcript timestamps (no raw audio needed). Pitch/energy runs off the same
raw PCM chunks already being streamed to Deepgram, via aubio (not librosa —
aubio is built for small repeated live chunks; librosa.pyin is a one-shot
full-file analyzer, see batch_analyzer.py for that).

Nothing here is a confidence/emotion diagnosis — every nudge is a hedged,
heuristic suggestion based on simple thresholds tuned by ear, not a trained
model. Keep the wording and the code framed that way.
"""

import aubio
import numpy as np

from ...shared.scoring_constants import FILLER_PHRASES, FILLER_WORDS, LONG_PAUSE_S, PACE_WPM_HIGH, PACE_WPM_LOW

# ---- tunable thresholds (tune after testing with real recordings) --------
# The filler lists, long-pause threshold and pace range are shared with
# scoring (shared/scoring_constants.py) so a live nudge and the report
# always agree on what counts.

PAUSE_THRESHOLD_SECONDS = LONG_PAUSE_S

PACE_WINDOW_SECONDS = 10.0
PACE_MIN_WINDOW_SECONDS = 3.0  # don't compute pace off less than this much speech
PACE_SUSTAINED_SECONDS = 6.0  # pace must stay out of range this long before flagging
PACE_RENOTIFY_SECONDS = 12.0  # don't re-flag the same sustained pace issue more often than this

PITCH_SAMPLE_RATE = 16000
PITCH_BUF_SIZE = 2048
PITCH_HOP_SIZE = 512
PITCH_CONFIDENCE_THRESHOLD = 0.5
PITCH_WINDOW_SECONDS = 2.5  # aubio analysis window
PITCH_HISTORY_SECONDS = 20.0  # rolling history used to judge variability
PITCH_MIN_HISTORY_WINDOWS = 4
PITCH_LOW_VARIATION_HZ = 12.0  # std below this over the rolling history => "monotone" nudge
ENERGY_LOW_RMS = 0.02  # rough "speaking quietly" heuristic on normalized [-1, 1] samples
TONE_NUDGE_COOLDOWN_SECONDS = 15.0


def _normalize_word(word):
    # Deepgram sometimes trails a cut-off disfluency with a hyphen (e.g.
    # "um-"), which would otherwise fail an exact-match lookup in
    # FILLER_WORDS.
    return (word or "").strip().lower().strip(".,!?;:\"'-")


class LiveWordTracker:
    """Per-connection state for pace/pause/filler-word detection from
    Deepgram's final-segment word timestamps. Timestamps are seconds
    relative to the start of the live connection (Deepgram's own clock), so
    they double as the "sustained for N seconds" clock too — no wall-clock
    needed."""

    def __init__(self):
        self._last_word_end = None
        self._window = []  # list of (word, start, end), pruned to PACE_WINDOW_SECONDS
        self._pace_out_of_range_since = None
        self._last_pace_notify_at = None
        self._pending_bigram = None  # previous normalized word, for two-word filler phrases

    def on_words(self, words):
        events = []
        for w in words:
            start, end = w.get("start"), w.get("end")
            if start is None or end is None:
                continue

            if self._last_word_end is not None:
                gap = start - self._last_word_end
                if gap >= PAUSE_THRESHOLD_SECONDS:
                    events.append(
                        {
                            "type": "live_feedback",
                            "issue": "pause",
                            "detail": f"Pause of about {gap:.1f}s before your next word — okay occasionally, but try not to lose momentum.",
                        }
                    )

            normalized = _normalize_word(w.get("word"))
            if normalized:
                if normalized in FILLER_WORDS:
                    events.append({"type": "live_feedback", "issue": "filler_word", "detail": f'Filler word: "{normalized}"'})
                elif self._pending_bigram and f"{self._pending_bigram} {normalized}" in FILLER_PHRASES:
                    events.append(
                        {"type": "live_feedback", "issue": "filler_word", "detail": f'Filler phrase: "{self._pending_bigram} {normalized}"'}
                    )
                self._pending_bigram = normalized

            self._window.append((w.get("word"), start, end))
            self._last_word_end = end

            events.extend(self._check_pace(end))

        if self._window:
            cutoff = self._window[-1][2] - PACE_WINDOW_SECONDS
            self._window = [item for item in self._window if item[2] >= cutoff]

        return events

    def _check_pace(self, now):
        if len(self._window) < 2:
            return []
        span = self._window[-1][2] - self._window[0][1]
        if span < PACE_MIN_WINDOW_SECONDS:
            return []
        wpm = len(self._window) / (span / 60.0)

        out_of_range = wpm < PACE_WPM_LOW or wpm > PACE_WPM_HIGH
        if not out_of_range:
            self._pace_out_of_range_since = None
            return []

        if self._pace_out_of_range_since is None:
            self._pace_out_of_range_since = now
            return []

        sustained_for = now - self._pace_out_of_range_since
        if sustained_for < PACE_SUSTAINED_SECONDS:
            return []
        if self._last_pace_notify_at is not None and (now - self._last_pace_notify_at) < PACE_RENOTIFY_SECONDS:
            return []

        self._last_pace_notify_at = now
        if wpm > PACE_WPM_HIGH:
            return [{"type": "live_feedback", "issue": "pace_fast", "detail": f"You've been speaking quickly (~{wpm:.0f} wpm) — try slowing down a little."}]
        return [{"type": "live_feedback", "issue": "pace_slow", "detail": f"You've been speaking slowly (~{wpm:.0f} wpm) — a bit more pace can help keep energy up."}]


class LivePitchTracker:
    """Per-connection state for pitch/energy via aubio, fed the same raw
    16-bit PCM mono chunks already being sent to Deepgram."""

    def __init__(self, sample_rate=PITCH_SAMPLE_RATE):
        self._sample_rate = sample_rate
        # "yinfft" was tried first but its get_confidence() is stuck at 0.0
        # on every hop in this aubio build regardless of signal quality (a
        # known yinfft quirk), which meant the >= threshold check below never
        # passed and no pitch ever accumulated. Plain "yin" reports real,
        # usable confidence values (0.6-1.0 on clean voiced audio) while
        # tracking pitch just as accurately.
        self._pitch_detector = aubio.pitch("yin", PITCH_BUF_SIZE, PITCH_HOP_SIZE, sample_rate)
        self._pitch_detector.set_unit("Hz")
        self._pitch_detector.set_silence(-40)
        self._byte_buffer = b""
        self._window_pitches = []
        self._window_rms = []
        self._window_elapsed = 0.0
        self._history = []  # list of (mean_pitch, mean_rms, window_end_time)
        self._elapsed = 0.0
        self._last_tone_notify_at = None

    def feed(self, pcm_bytes):
        events = []
        self._byte_buffer += pcm_bytes
        hop_bytes = PITCH_HOP_SIZE * 2  # 16-bit samples

        while len(self._byte_buffer) >= hop_bytes:
            chunk = self._byte_buffer[:hop_bytes]
            self._byte_buffer = self._byte_buffer[hop_bytes:]

            samples = np.frombuffer(chunk, dtype="<i2").astype(np.float32) / 32768.0
            pitch_hz = self._pitch_detector(samples)[0]
            confidence = self._pitch_detector.get_confidence()
            rms = float(np.sqrt(np.mean(np.square(samples)))) if samples.size else 0.0

            hop_duration = PITCH_HOP_SIZE / self._sample_rate
            self._elapsed += hop_duration
            self._window_elapsed += hop_duration
            self._window_rms.append(rms)
            if pitch_hz > 0 and confidence >= PITCH_CONFIDENCE_THRESHOLD:
                self._window_pitches.append(float(pitch_hz))

            if self._window_elapsed >= PITCH_WINDOW_SECONDS:
                events.extend(self._close_window())

        return events

    def _close_window(self):
        events = []
        mean_pitch = float(np.mean(self._window_pitches)) if self._window_pitches else None
        mean_rms = float(np.mean(self._window_rms)) if self._window_rms else 0.0
        self._history.append((mean_pitch, mean_rms, self._elapsed))
        cutoff = self._elapsed - PITCH_HISTORY_SECONDS
        self._history = [h for h in self._history if h[2] >= cutoff]

        self._window_pitches = []
        self._window_rms = []
        self._window_elapsed = 0.0

        events.extend(self._check_tone())
        return events

    def _check_tone(self):
        if len(self._history) < PITCH_MIN_HISTORY_WINDOWS:
            return []
        if self._last_tone_notify_at is not None and (self._elapsed - self._last_tone_notify_at) < TONE_NUDGE_COOLDOWN_SECONDS:
            return []

        pitches = [h[0] for h in self._history if h[0] is not None]
        rms_values = [h[1] for h in self._history]
        detail = None

        if len(pitches) >= PITCH_MIN_HISTORY_WINDOWS:
            pitch_std = float(np.std(pitches))
            if pitch_std < PITCH_LOW_VARIATION_HZ:
                detail = "Your tone has been fairly flat for a bit — try adding more vocal variation to keep it engaging."

        if detail is None and rms_values and float(np.mean(rms_values)) < ENERGY_LOW_RMS:
            detail = "You've been speaking quite quietly — a little more energy in your voice can help."

        if detail is None:
            return []

        self._last_tone_notify_at = self._elapsed
        return [{"type": "live_feedback", "issue": "tone", "detail": detail}]


class LiveFeedbackTracker:
    """One instance per live-transcript WebSocket connection. Only
    instantiate/use this when the session's mode is tutor — mock mode should
    skip Track 1 entirely (see websocket.py)."""

    def __init__(self):
        self._words = LiveWordTracker()
        self._pitch = LivePitchTracker()

    def on_transcript_result(self, words):
        return self._words.on_words(words)

    def on_audio_chunk(self, pcm_bytes):
        return self._pitch.feed(pcm_bytes)
