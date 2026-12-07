"""Part B: live-path accuracy. Streams PCM through the REAL live-transcript
WebSocket exactly like the browser (16 kHz mono 16-bit PCM chunks, real-
time pacing, {"type":"finalize"} end-of-answer handling), on a clean
subset and a babble@10dB subset, and computes WER the same way as batch.

Note on comparability with Part A's batch babble@10dB cell: same source
utterances' pool size and the same noise recipe (babble, 10 dB), but an
independently-drawn noise realization — live streaming consumes audio as
a feed rather than reusing a cached mixed file. Documented here and in
summary.md rather than silently assumed identical.
"""

import asyncio

import numpy as np

import audio_io
import dataset_prep
import noise as noise_mod
from app_client import LIVE_SAMPLE_RATE, stream_live


def run(clean_n=20, noisy_n=20, seed=42, log=print, email=None, token=None):
    log(f"[Part B] Fetching live-path subsets: clean={clean_n}, babble@10dB={noisy_n} (reuses Part A's cache if sizes match)...")
    clean_pool = dataset_prep.fetch_subset("clean", clean_n, seed=seed, extra_for_babble=0)
    noisy_base_pool = dataset_prep.fetch_subset("clean", noisy_n, seed=seed + 1, extra_for_babble=6)
    base_utts = noisy_base_pool[:noisy_n]
    babble_talkers = [audio_io.read_wav_mono16k(item["path"]) for item in noisy_base_pool[noisy_n:]]
    rng = np.random.default_rng(seed + 50)  # independent draw from Part A's noise cells — see module docstring

    rows = []

    async def go():
        log(f"[Part B] Streaming {len(clean_pool)} clean utterances through the real live WebSocket...")
        for item in clean_pool:
            arr = audio_io.read_wav_mono16k(item["path"])
            pcm = audio_io.float_to_pcm16_bytes(arr)
            result = await stream_live(token, pcm)
            rows.append({
                "part": "B", "condition": "live_clean", "noise": None, "snr": None,
                "reference": item["text"], "hypothesis": result["final_transcript"],
                "first_partial_s": result["first_partial_s"], "final_s": result["final_s"],
                "chunks_sent": result["chunks_sent"], "bytes_sent": result["bytes_sent"],
            })

        log(f"[Part B] Streaming {len(base_utts)} babble@10dB utterances through the real live WebSocket...")
        for item in base_utts:
            arr = audio_io.read_wav_mono16k(item["path"])
            n = noise_mod.babble_noise(len(arr), babble_talkers, rng)
            mixed, scale = noise_mod.mix_at_snr(arr, n, 10)
            pcm = audio_io.float_to_pcm16_bytes(mixed)
            result = await stream_live(token, pcm)
            rows.append({
                "part": "B", "condition": "live_babble10db", "noise": "babble", "snr": 10,
                "reference": item["text"], "hypothesis": result["final_transcript"],
                "first_partial_s": result["first_partial_s"], "final_s": result["final_s"],
                "chunks_sent": result["chunks_sent"], "bytes_sent": result["bytes_sent"], "noise_scale": scale,
            })

    asyncio.run(go())
    return {"rows": rows, "sample_rate": LIVE_SAMPLE_RATE}
