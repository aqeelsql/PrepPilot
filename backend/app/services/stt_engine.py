import os

from deepgram import DeepgramClient, PrerecordedOptions
from dotenv import load_dotenv

from .speech_service import bypass_proxy_for_deepgram
from .stt_vocabulary import build_deepgram_keywords

load_dotenv()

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


def _extract_best_transcript(response):
    try:
        data = response.to_dict() if hasattr(response, "to_dict") else response
        alternatives = data["results"]["channels"][0]["alternatives"]
    except Exception:
        return ""

    for alternative in alternatives:
        if hasattr(alternative, "to_dict"):
            alternative = alternative.to_dict()
        transcript = (alternative.get("transcript") or "").strip()
        if transcript:
            return transcript
    return ""


def _options(keyword_list=None):
    return PrerecordedOptions(
        model=os.getenv("DEEPGRAM_STT_MODEL", "nova-2"),
        language=os.getenv("DEEPGRAM_LANGUAGE", "en-US"),
        keywords=keyword_list or None,
        smart_format=True,
        punctuate=True,
        utterances=True,
    )


def transcribe_audio(audio_bytes, mimetype=None, keywords=None):
    try:
        if not audio_bytes:
            print("[STT Engine] No audio bytes received")
            return ""

        if len(audio_bytes) < 1000:
            print(f"[STT Engine] Audio too small: {len(audio_bytes)} bytes - mic may not be recording")
            return ""

        client = _deepgram_client()
        if not client:
            return ""

        print(f"[STT Engine] Transcribing {len(audio_bytes)} bytes...")

        payload = {"buffer": audio_bytes}
        if mimetype:
            payload["mimetype"] = mimetype

        keyword_list = keywords or build_deepgram_keywords()
        try:
            response = client.listen.prerecorded.v("1").transcribe_file(payload, _options(keyword_list))
        except Exception as boosted_error:
            if not keyword_list:
                raise
            print(f"[STT Engine] Boosted transcription failed, retrying without keywords: {type(boosted_error).__name__}: {boosted_error}")
            response = client.listen.prerecorded.v("1").transcribe_file(payload, _options())

        transcript = _extract_best_transcript(response)
        if not transcript and keyword_list:
            print("[STT Engine] Boosted transcription returned empty text, retrying without keywords")
            response = client.listen.prerecorded.v("1").transcribe_file(payload, _options())
            transcript = _extract_best_transcript(response)

        if not transcript:
            print("[STT Engine] Deepgram returned empty transcript - no speech detected in audio")
            return ""

        print(f"[STT Engine] Transcript: {transcript}")
        return transcript.strip()

    except Exception as e:
        print(f"[STT Engine] Error: {type(e).__name__}: {e}")
        return ""
