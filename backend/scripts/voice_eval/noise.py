"""Deterministic, locally-generated noise for the noise-robustness cells —
no downloads. All signals are float32 in [-1, 1]; SNR mixing follows the
standard definition SNR_dB = 10*log10(P_signal / P_noise), achieved by
scaling the noise (never the speech) to hit the target ratio exactly.
"""

import numpy as np


def white_noise(n_samples, rng):
    return rng.standard_normal(n_samples).astype(np.float32)


def pink_noise(n_samples, rng):
    """Voss-McCartney-style via FFT filtering: white noise shaped by 1/sqrt(f)
    in the frequency domain gives a 1/f power spectrum (pink)."""
    white = rng.standard_normal(n_samples)
    spectrum = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n_samples)
    freqs[0] = freqs[1] if len(freqs) > 1 else 1.0  # avoid divide-by-zero at DC
    spectrum = spectrum / np.sqrt(freqs)
    pink = np.fft.irfft(spectrum, n=n_samples)
    return (pink / (np.max(np.abs(pink)) + 1e-9)).astype(np.float32)


def babble_noise(target_len, talker_clips, rng):
    """Mix of 3 other utterances (talker_clips: list of float32 arrays),
    each tiled/trimmed to target_len and given a random start offset so
    they don't all begin in sync, then summed."""
    if len(talker_clips) < 3:
        raise ValueError("babble_noise needs at least 3 talker clips")
    mix = np.zeros(target_len, dtype=np.float32)
    for clip in talker_clips[:3]:
        if len(clip) == 0:
            continue
        tiled = np.tile(clip, int(np.ceil(target_len / len(clip))) + 1)
        offset = int(rng.integers(0, len(clip)))
        mix += tiled[offset: offset + target_len]
    peak = np.max(np.abs(mix))
    return (mix / peak if peak > 0 else mix).astype(np.float32)


def mix_at_snr(speech, noise, snr_db):
    """Scales `noise` (not `speech`) so the mix hits exactly `snr_db`,
    returns (mixed, scale_factor) — scale_factor is recorded in results.csv
    so the exact procedure is auditable, not just asserted."""
    n = len(speech)
    noise = noise[:n] if len(noise) >= n else np.tile(noise, int(np.ceil(n / len(noise))))[:n]
    speech_power = np.mean(speech.astype(np.float64) ** 2)
    noise_power = np.mean(noise.astype(np.float64) ** 2)
    if noise_power == 0 or speech_power == 0:
        return speech.copy(), 0.0
    target_noise_power = speech_power / (10 ** (snr_db / 10))
    scale = float(np.sqrt(target_noise_power / noise_power))
    mixed = speech + scale * noise
    peak = np.max(np.abs(mixed))
    if peak > 1.0:
        mixed = mixed / peak  # avoid clipping; peak is recorded by the caller if needed
    return mixed.astype(np.float32), scale
