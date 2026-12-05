import base64
import os

from ...shared.errors import SpeechServiceError
from ...shared.network import bypass_proxy_for_deepgram

_deepgram = None


def _deepgram_client():
    global _deepgram
    if _deepgram:
        return _deepgram

    api_key = (os.getenv("DEEPGRAM_API_KEY") or "").strip()
    if not api_key or api_key.lower() in {"your_key_here", "replace_with_your_deepgram_api_key"}:
        raise SpeechServiceError("DEEPGRAM_API_KEY is missing. Add a valid key in backend/.env.")

    try:
        from deepgram import DeepgramClient

        bypass_proxy_for_deepgram()
        _deepgram = DeepgramClient(api_key)
        return _deepgram
    except Exception as error:
        raise SpeechServiceError(f"Deepgram client could not be initialized: {type(error).__name__}: {error}") from error


def text_to_speech(text):
    try:
        if not text:
            raise SpeechServiceError("Text is required for Deepgram TTS.")

        from deepgram import SpeakOptions

        options = SpeakOptions(
            model=os.getenv("DEEPGRAM_TTS_MODEL") or "aura-orion-en",
            encoding="linear16",
            container="wav",
        )

        response = _deepgram_client().speak.v("1").stream({"text": text}, options)
        audio_bytes = response.stream.read()
        audio_base64 = base64.b64encode(audio_bytes).decode("utf-8")

        print("[TTS Engine] Audio generated successfully")
        return audio_base64

    except SpeechServiceError:
        raise
    except Exception as error:
        raise SpeechServiceError(f"Deepgram TTS failed: {type(error).__name__}: {error}") from error
