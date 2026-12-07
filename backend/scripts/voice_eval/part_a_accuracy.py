"""Part A: batch recognition accuracy — clean, harder speech (test-other),
and a noise-robustness grid, all transcribed through the app's real batch
function (via probe_client -> app_probe.py, running under the app's own
venv). Returns flat rows; wer_utils/report.py do the corpus-WER/CI math.
"""

import base64
import time

import numpy as np

import audio_io
import dataset_prep
import noise as noise_mod
from probe_client import AppProbe

NOISE_TYPES = ["white", "pink", "babble"]
SNR_LEVELS_DB = [20, 10, 5]


def _transcribe(probe, float_arr):
    wav_bytes = audio_io.float_to_wav_bytes(float_arr)
    b64 = base64.b64encode(wav_bytes).decode()
    started = time.monotonic()
    resp = probe.call(op="stt", audio_b64=b64, mimetype="audio/wav")
    latency_s = time.monotonic() - started
    return (resp.get("transcript", "") if resp.get("ok") else ""), latency_s, resp.get("error")


def run(clean_n=60, other_n=60, noise_base_n=20, seed=42, log=print):
    log(f"[Part A] Fetching LibriSpeech subsets: clean={clean_n}, other={other_n}, noise-base={noise_base_n} (cached after first run)...")
    clean_pool = dataset_prep.fetch_subset("clean", clean_n, seed=seed, extra_for_babble=0)
    other_pool = dataset_prep.fetch_subset("other", other_n, seed=seed, extra_for_babble=0)
    noise_pool = dataset_prep.fetch_subset("clean", noise_base_n, seed=seed + 1, extra_for_babble=6)
    base_utts = noise_pool[:noise_base_n]
    babble_talkers = [audio_io.read_wav_mono16k(item["path"]) for item in noise_pool[noise_base_n:]]

    probe = AppProbe()
    config = probe.call(op="config")
    rows = []
    rng = np.random.default_rng(seed + 2)

    try:
        log(f"[Part A] Transcribing {len(clean_pool)} clean utterances...")
        for item in clean_pool:
            arr = audio_io.read_wav_mono16k(item["path"])
            hyp, latency_s, error = _transcribe(probe, arr)
            rows.append({"part": "A", "condition": "clean", "noise": None, "snr": None,
                         "reference": item["text"], "hypothesis": hyp, "latency_s": latency_s, "error": error})

        log(f"[Part A] Transcribing {len(other_pool)} test-other utterances...")
        for item in other_pool:
            arr = audio_io.read_wav_mono16k(item["path"])
            hyp, latency_s, error = _transcribe(probe, arr)
            rows.append({"part": "A", "condition": "other", "noise": None, "snr": None,
                         "reference": item["text"], "hypothesis": hyp, "latency_s": latency_s, "error": error})

        for noise_type in NOISE_TYPES:
            for snr_db in SNR_LEVELS_DB:
                log(f"[Part A] Noise cell {noise_type} @ {snr_db} dB on {len(base_utts)} utterances...")
                for item in base_utts:
                    arr = audio_io.read_wav_mono16k(item["path"])
                    if noise_type == "white":
                        n = noise_mod.white_noise(len(arr), rng)
                    elif noise_type == "pink":
                        n = noise_mod.pink_noise(len(arr), rng)
                    else:
                        n = noise_mod.babble_noise(len(arr), babble_talkers, rng)
                    mixed, scale = noise_mod.mix_at_snr(arr, n, snr_db)
                    hyp, latency_s, error = _transcribe(probe, mixed)
                    rows.append({"part": "A", "condition": "noise", "noise": noise_type, "snr": snr_db,
                                 "reference": item["text"], "hypothesis": hyp, "latency_s": latency_s,
                                 "error": error, "noise_scale": scale})
    finally:
        probe.close()

    return {"rows": rows, "stt_model": config.get("sttModel"), "language": config.get("language")}
