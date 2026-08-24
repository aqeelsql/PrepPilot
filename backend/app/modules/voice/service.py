from . import batch_analyzer, pcm_store, stt_engine, vocabulary


def transcribe(audio_bytes, mimetype=None, keywords=None):
    """Returns {"transcript": str, "words": list[{"word","start","end"}]}."""
    return stt_engine.transcribe_audio(audio_bytes, mimetype, keywords=keywords)


def build_keywords(job_role="", job_description="", resume_summary="", job_keywords="", limit=40):
    return vocabulary.build_keywords(job_role, job_description, resume_summary, job_keywords, limit)


def analyze_answer(pcm_bytes, words):
    """Track 2 — full-recording batch analysis, runs once per answer regardless
    of interview mode, on the raw PCM buffered during the live WebSocket
    connection (see pcm_store.py). See batch_analyzer.py for the heuristics."""
    return batch_analyzer.analyze_answer(pcm_bytes, words)


def take_buffered_pcm(session_id):
    """Pops the raw PCM voice/websocket.py buffered during this session's most
    recent live-transcript connection — the hand-off Track 2 uses instead of
    decoding the recorded webm answer."""
    return pcm_store.take_pcm(session_id)
