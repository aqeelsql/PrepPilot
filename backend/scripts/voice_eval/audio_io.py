"""Small audio-format helpers shared across parts. float32 arrays are
always in [-1, 1]; PCM bytes are always 16-bit signed little-endian mono.
"""

import io
import wave

import numpy as np
import soundfile as sf

SR = 16000


def read_wav_mono16k(path):
    data, sr = sf.read(str(path), dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    if sr != SR:
        raise ValueError(f"{path} is {sr} Hz, expected {SR} — resample before caching it")
    return data


def float_to_pcm16_bytes(arr):
    clipped = np.clip(arr, -1.0, 1.0)
    return (clipped * 32767).astype("<i2").tobytes()


def pcm16_bytes_to_float(pcm_bytes):
    return (np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32)) / 32768.0


def pcm16_to_wav_bytes(pcm_bytes, sr=SR):
    """Wraps raw headerless PCM in a minimal WAV container (stdlib `wave`,
    no extra dependency) — what the real submit_answer endpoint and the
    batch-STT function both expect as an uploaded/transcribed audio file."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sr)
        wav_file.writeframes(pcm_bytes)
    return buffer.getvalue()


def float_to_wav_bytes(arr, sr=SR):
    return pcm16_to_wav_bytes(float_to_pcm16_bytes(arr), sr)
