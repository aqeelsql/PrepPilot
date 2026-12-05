import os

from deepgram import DeepgramClient, PrerecordedOptions

from ...shared.network import bypass_proxy_for_deepgram
from .vocabulary import build_keywords

deepgram = None


def _deepgram_client():
    global deepgram
    if deepgram:
        return deepgram

    api_key = (os.getenv("DEEPGRAM_API_KEY") or "").strip()
    if not api_key or api_key.lower() in {"your_key_here", "replace_with_your_deepgram_api_key"}:
        print("[STT Engine] DEEPGRAM_API_KEY is missing")
        return None

    bypass_proxy_for_deepgram()
    deepgram = DeepgramClient(api_key)
    return deepgram


def _extract_best_alternative(response):
    try:
        data = response.to_dict() if hasattr(response, "to_dict") else response
        alternatives = data["results"]["channels"][0]["alternatives"]
    except Exception:
        return None

    for alternative in alternatives:
        if hasattr(alternative, "to_dict"):
            alternative = alternative.to_dict()
        transcript = (alternative.get("transcript") or "").strip()
        if transcript:
            return alternative
    return None


def _extract_words(alternative):
    """Deepgram returns per-word start/end timestamps (seconds) and a
    per-word confidence (0-1) on every alternative by default. Timestamps
    are used by voice.batch_analyzer for pause/pace counts over the full
    answer; confidence isn't consumed by scoring — it's carried through so
    the frontend can flag low-confidence words. Mirrors what the live path
    extracts from streaming results."""
    words = alternative.get("words") or []
    return [
        {
            "word": (w.get("word") or w.get("punctuated_word") or "").strip(),
            "start": w.get("start"),
            "end": w.get("end"),
            "confidence": w.get("confidence"),
        }
        for w in words
        if w.get("start") is not None and w.get("end") is not None
    ]


def _options(keyword_list=None, model=None, language=None):
    """`model`/`language` override the env defaults — used by
    scripts/replay_answer_audio.py to A/B different models/languages
    against the same saved audio without touching the environment."""
    return PrerecordedOptions(
        model=model or os.getenv("DEEPGRAM_STT_MODEL", "nova-2"),
        language=language or os.getenv("DEEPGRAM_LANGUAGE", "en-US"),
        keywords=keyword_list or None,
        smart_format=True,
        punctuate=True,
        utterances=True,
        # Same reasoning as the live path (websocket.py) — Deepgram drops
        # "um"/"uh"-style disfluencies from the transcript unless this is
        # set, which was silently starving batch_analyzer's filler-word count.
        filler_words=True,
    )


def transcribe_audio(audio_bytes, mimetype=None, keywords=None, model=None, language=None):
    """Returns {"transcript": str, "words": list[{"word","start","end","confidence"}]}.
    `words` is [] whenever transcription fails/returns empty — callers that
    only need the text can keep doing `result["transcript"]`. `model`/
    `language` override the env defaults (see _options)."""
    empty = {"transcript": "", "words": []}
    try:
        if not audio_bytes:
            print("[STT Engine] No audio bytes received")
            return empty

        if len(audio_bytes) < 1000:
            print(f"[STT Engine] Audio too small: {len(audio_bytes)} bytes - mic may not be recording")
            return empty

        client = _deepgram_client()
        if not client:
            return empty

        print(f"[STT Engine] Transcribing {len(audio_bytes)} bytes...")

        payload = {"buffer": audio_bytes}
        if mimetype:
            payload["mimetype"] = mimetype

        keyword_list = keywords if keywords is not None else build_keywords()
        try:
            response = client.listen.prerecorded.v("1").transcribe_file(payload, _options(keyword_list, model, language))
        except Exception as boosted_error:
            if not keyword_list:
                raise
            print(f"[STT Engine] Boosted transcription failed, retrying without keywords: {type(boosted_error).__name__}: {boosted_error}")
            response = client.listen.prerecorded.v("1").transcribe_file(payload, _options(model=model, language=language))

        alternative = _extract_best_alternative(response)
        if not alternative and keyword_list:
            print("[STT Engine] Boosted transcription returned empty text, retrying without keywords")
            response = client.listen.prerecorded.v("1").transcribe_file(payload, _options(model=model, language=language))
            alternative = _extract_best_alternative(response)

        if not alternative:
            print("[STT Engine] Deepgram returned empty transcript - no speech detected in audio")
            return empty

        transcript = (alternative.get("transcript") or "").strip()
        print(f"[STT Engine] Transcript: {transcript}")
        return {"transcript": transcript, "words": _extract_words(alternative)}

    except Exception as e:
        print(f"[STT Engine] Error: {type(e).__name__}: {e}")
        return empty
