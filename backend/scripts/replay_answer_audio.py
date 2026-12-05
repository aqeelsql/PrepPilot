"""
Replays a saved answer's audio through Deepgram's prerecorded API — for
comparing transcription accuracy against what was actually stored during
the real interview, and for A/B testing a different model/language against
the exact same recording.

Only works on audio saved by DEBUG_SAVE_ANSWER_AUDIO=1 (see
app/shared/debug_audio.py): backend/.debug-audio/<sessionId>/<answerId>.*

Run from backend/:
    python -m scripts.replay_answer_audio .debug-audio/<sessionId>/<answerId>.webm
    python -m scripts.replay_answer_audio .debug-audio/<sessionId> --model nova-3 --language en
    python -m scripts.replay_answer_audio .debug-audio/<sessionId>/<answerId>.pcm
"""

import argparse
import io
import json
import sys
import wave
from pathlib import Path

from app.modules.voice.stt_engine import transcribe_audio

# Matches the live path's fixed capture format (see voice/websocket.py).
PCM_SAMPLE_RATE = 16000
PCM_SAMPLE_WIDTH = 2  # 16-bit
PCM_CHANNELS = 1

MIMETYPE_BY_EXTENSION = {
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".mp4": "audio/mp4",
}
LOW_CONFIDENCE_THRESHOLD = 0.6


def wrap_pcm_as_wav(pcm_bytes):
    """Deepgram's prerecorded API needs a container it can decode; raw PCM
    has none, so wrap it in a minimal WAV header (stdlib `wave`, no new
    dependency) — same 16kHz mono 16-bit format the live path always sends."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(PCM_CHANNELS)
        wav_file.setsampwidth(PCM_SAMPLE_WIDTH)
        wav_file.setframerate(PCM_SAMPLE_RATE)
        wav_file.writeframes(pcm_bytes)
    return buffer.getvalue()


def load_audio(path):
    if path.suffix == ".pcm":
        return wrap_pcm_as_wav(path.read_bytes()), "audio/wav"
    return path.read_bytes(), MIMETYPE_BY_EXTENSION.get(path.suffix, "audio/webm")


def sidecar_for(path):
    sidecar_path = path.with_suffix(".json")
    if not sidecar_path.exists():
        return None
    try:
        return json.loads(sidecar_path.read_text())
    except Exception:
        return None


def find_audio_files(path):
    if path.is_file():
        return [path]
    extensions = set(MIMETYPE_BY_EXTENSION) | {".pcm"}
    return sorted(p for p in path.iterdir() if p.suffix in extensions)


def replay_one(path, model, language):
    audio_bytes, mimetype = load_audio(path)
    # keywords=[]: isolate the model/language comparison from keyword
    # boosting, which the real interview applies per-session.
    result = transcribe_audio(audio_bytes, mimetype=mimetype, keywords=[], model=model, language=language)

    print(f"\n=== {path} ===")
    sidecar = sidecar_for(path)
    if sidecar:
        print(f"  live transcript (stored):   {sidecar.get('liveTranscript')!r}")
        print(f"  batch transcript (stored):  {sidecar.get('batchTranscript')!r}")
        print(f"  model/language used then:   {sidecar.get('deepgramModel')} / {sidecar.get('deepgramLanguage')}")
    print(f"  replay transcript ({model or 'env default'} / {language or 'env default'}): {result['transcript']!r}")

    low_confidence = [w for w in result["words"] if w.get("confidence") is not None and w["confidence"] < LOW_CONFIDENCE_THRESHOLD]
    if low_confidence:
        print(f"  low-confidence words (<{LOW_CONFIDENCE_THRESHOLD}): {[(w['word'], round(w['confidence'], 2)) for w in low_confidence]}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", help="A saved answer file (.webm/.pcm/...) or a session folder under backend/.debug-audio/")
    parser.add_argument("--model", default=None, help="Override DEEPGRAM_STT_MODEL for this replay only")
    parser.add_argument("--language", default=None, help="Override DEEPGRAM_LANGUAGE for this replay only")
    args = parser.parse_args()

    path = Path(args.path)
    if not path.exists():
        print(f"No such file or directory: {path}")
        sys.exit(1)

    files = find_audio_files(path)
    if not files:
        print(f"No saved answer audio found under {path}")
        sys.exit(1)

    for file_path in files:
        replay_one(file_path, args.model, args.language)


if __name__ == "__main__":
    main()
