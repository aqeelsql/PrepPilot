"""Fetches fixed-seed subsets of LibriSpeech test-clean/test-other via the
Hugging Face `datasets` library (streaming — no full-corpus download),
converts each utterance to 16 kHz mono 16-bit PCM WAV, and caches them
under voice_eval/data/ (gitignored). Re-running with the same seed reuses
the cache instead of re-fetching.

Dataset: openslr/librispeech_asr, configs "clean"/"other", split "test".
Audio is decoded with soundfile (not the datasets library's own audio
decoder, which needs an extra `torchcodec`/torch dependency we don't want
to pull in for this) via Audio(decode=False) + raw FLAC bytes.
"""

import io
import random
from pathlib import Path

import soundfile as sf
from datasets import Audio, load_dataset

DATA_DIR = Path(__file__).resolve().parent / "data"
TARGET_SR = 16000


def _wav_path(config, n, seed):
    # Keyed by (config, seed, n) — a different call (different pool size or
    # seed) must never land in the same folder, or it silently overwrites
    # files a still-in-use path from an earlier fetch_subset() call points
    # to (that exact bug hit Part B's "clean" and "noise-base" pools, which
    # both used config="clean" with different seed/n).
    folder = DATA_DIR / f"librispeech_{config}_seed{seed}_n{n}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder, [folder / f"{i:04d}.wav" for i in range(n)]


def fetch_subset(config, n, seed=42, extra_for_babble=6):
    """Returns a list of dicts {"path": Path, "text": str} of length
    n + extra_for_babble (the extras are reserved as babble background
    talkers so they're never also used as a target utterance). Cached on
    disk; a second call with the same (config, n, seed) is instant."""
    total = n + extra_for_babble
    folder, wav_paths = _wav_path(config, total, seed)
    meta_path = folder / "meta.json"
    import json

    if meta_path.exists() and all(p.exists() for p in wav_paths):
        meta = json.loads(meta_path.read_text())
        if meta.get("n") == total and meta.get("seed") == seed:
            return [{"path": wav_paths[i], "text": meta["texts"][i]} for i in range(total)]

    ds = load_dataset("openslr/librispeech_asr", config, split="test", streaming=True, trust_remote_code=False)
    ds = ds.cast_column("audio", Audio(decode=False))
    # A streaming dataset's own .shuffle() buffers rather than true-shuffles
    # the whole split; reservoir-sampling locally over a fixed-size prefix
    # with a seeded RNG is simpler to reason about and fully reproducible.
    rng = random.Random(seed)
    reservoir = []
    buffer_scan = total * 20  # scan a bounded prefix, not the whole split
    for i, item in enumerate(ds):
        if i >= buffer_scan:
            break
        if len(reservoir) < total:
            reservoir.append(item)
        else:
            j = rng.randint(0, i)
            if j < total:
                reservoir[j] = item
    if len(reservoir) < total:
        raise RuntimeError(f"Only found {len(reservoir)} utterances for config={config}, needed {total}")
    rng.shuffle(reservoir)  # order shouldn't correlate with original dataset order

    texts = []
    for item, wav_path in zip(reservoir, wav_paths):
        audio_bytes = item["audio"]["bytes"]
        data, sr = sf.read(io.BytesIO(audio_bytes), dtype="float32")
        if data.ndim > 1:
            data = data.mean(axis=1)
        if sr != TARGET_SR:
            import scipy.signal

            data = scipy.signal.resample_poly(data, TARGET_SR, sr).astype("float32")
        sf.write(str(wav_path), data, TARGET_SR, subtype="PCM_16")
        texts.append(item["text"])

    meta_path.write_text(__import__("json").dumps({"n": total, "seed": seed, "texts": texts}))
    return [{"path": wav_paths[i], "text": texts[i]} for i in range(total)]
