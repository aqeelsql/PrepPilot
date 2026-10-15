import threading
from concurrent.futures import ProcessPoolExecutor

from . import batch_analyzer, pcm_store, stt_engine, vocabulary

# librosa's pitch tracker holds the GIL for most of its ~2 s per minute of
# audio; run in-process it froze the whole server (event loop, other
# requests, the live-transcript socket) for up to ~0.9 s at a time. One
# worker process keeps it off the server's interpreter entirely.
AUDIO_ANALYSIS_TIMEOUT_S = 120
_pool = None
_pool_lock = threading.Lock()


def _audio_pool():
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ProcessPoolExecutor(max_workers=1)
        return _pool


def transcribe(audio_bytes, mimetype=None, keywords=None):
    """Returns {"transcript": str, "words": list[{"word","start","end"}]}."""
    return stt_engine.transcribe_audio(audio_bytes, mimetype, keywords=keywords)


def build_keywords(job_role="", job_description="", resume_summary="", job_keywords="", limit=40):
    return vocabulary.build_keywords(job_role, job_description, resume_summary, job_keywords, limit)


def transcript_metrics(words, text="", duration_s=None):
    """Track 2, transcript half — fillers, hedges, pauses, pace and first-word
    time from Deepgram word timestamps (or plain text when that's all there
    is). Works without raw audio. See batch_analyzer.py."""
    return batch_analyzer.transcript_metrics(words, text, duration_s)


def audio_metrics(pcm_bytes):
    """Track 2, audio half — pitch variation (semitones), energy variation and
    loudness from the raw PCM buffered during the live WebSocket connection
    (see pcm_store.py). See batch_analyzer.py. Runs in a worker process (see
    _audio_pool) and blocks only the calling background thread."""
    return _audio_pool().submit(batch_analyzer.audio_metrics, pcm_bytes).result(timeout=AUDIO_ANALYSIS_TIMEOUT_S)


def take_buffered_pcm(session_id):
    """Pops the raw PCM voice/websocket.py buffered during this session's most
    recent live-transcript connection — the hand-off Track 2 uses instead of
    decoding the recorded webm answer."""
    return pcm_store.take_pcm(session_id)
