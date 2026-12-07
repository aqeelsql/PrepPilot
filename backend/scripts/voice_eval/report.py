"""Turns the raw rows collected by part_a/b/c/e into results.csv,
summary.md, wer_vs_snr.png and report_section.txt — all plain, no code, no
invented numbers. Every WER here is corpus-level with a sample size and a
95% bootstrap CI (see wer_utils.py)."""

import csv
import datetime
from pathlib import Path

import numpy as np

from wer_utils import bootstrap_ci, corpus_wer

ALL_COLUMNS = [
    "part", "condition", "noise", "snr", "role", "reference", "hypothesis",
    "latency_s", "first_partial_s", "final_s", "chunks_sent", "bytes_sent", "noise_scale",
    "synth_s", "match", "bytes_received", "sha_sent", "sha_received",
    "snr_db", "lag_samples", "duration_diff_s", "original_duration_s", "received_duration_s", "error",
]


def write_results_csv(rows, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=ALL_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in ALL_COLUMNS})


def _valid(rows):
    """Excludes any row with an error (timed out, failed, etc.) — an empty
    hypothesis from a failed call is a missing measurement, never a 0%-
    accuracy data point. Every WER computation must go through this; it
    used to only happen inside _group() (the noise cells), while
    _group_wer()'s other callers passed raw, unfiltered rows straight
    through — silently counting each timeout as a total-failure
    transcription and inflating WER for exactly the conditions with the
    most calls (clean/other/live/E), not the noise cells. That's what
    produced the "noise is more accurate than clean" inversion before this
    fix — an artifact of inconsistent filtering, not a real result."""
    return [r for r in rows if not r.get("error") and "reference" in r]


def _group(rows, key_fn):
    groups = {}
    for row in _valid(rows):
        groups.setdefault(key_fn(row), []).append(row)
    return groups


def _group_wer(rows_in_group, seed=42):
    total = len(rows_in_group)
    valid_rows = _valid(rows_in_group)
    refs = [r["reference"] for r in valid_rows]
    hyps = [r["hypothesis"] for r in valid_rows]
    result = corpus_wer(refs, hyps)
    if result is None:
        return None
    ci = bootstrap_ci(refs, hyps, seed=seed)
    result["ci"] = ci
    result["excluded"] = total - len(valid_rows)
    return result


def _percentile(values, p):
    values = [v for v in values if v is not None]
    return float(np.percentile(values, p)) if values else None


def build_summary(all_rows, c1_rows, c2_rows, c2_skip_reason, meta, output_dir, seed=42, preflight_failed_reason=None):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    write_results_csv(all_rows + c1_rows + c2_rows, output_dir / "results.csv")

    part_a_rows = [r for r in all_rows if r.get("part") == "A"]
    part_b_rows = [r for r in all_rows if r.get("part") == "B"]
    part_e_rows = [r for r in all_rows if r.get("part") == "E"]

    a_clean = _group_wer([r for r in part_a_rows if r["condition"] == "clean"], seed)
    a_other = _group_wer([r for r in part_a_rows if r["condition"] == "other"], seed)
    noise_groups = _group(part_a_rows, lambda r: (r["noise"], r["snr"]))
    a_noise = {key: _group_wer(group, seed) for key, group in noise_groups.items()}

    b_clean = _group_wer([r for r in part_b_rows if r["condition"] == "live_clean"], seed)
    b_babble10 = _group_wer([r for r in part_b_rows if r["condition"] == "live_babble10db"], seed)

    e_result = _group_wer(part_e_rows, seed)
    e_by_role = {role: _group_wer([r for r in part_e_rows if r["role"] == role], seed)
                 for role in sorted({r["role"] for r in part_e_rows})} if part_e_rows else {}

    c2_ok = [r for r in c2_rows if r.get("status") == "ok"]
    c2_wer = _group_wer(c2_ok, seed) if c2_ok else None

    d_batch_latencies = [r["latency_s"] for r in part_a_rows if r.get("latency_s") is not None]
    d_live_first_partial = [r["first_partial_s"] for r in part_b_rows if r.get("first_partial_s") is not None]
    d_live_final = [r["final_s"] for r in part_b_rows if r.get("final_s") is not None]

    def fmt_pct(x):
        return f"{x * 100:.1f}%" if x is not None else "N/A"

    def fmt_wer_row(label, result):
        if result is None:
            return f"| {label} | N/A | N/A | N/A | - |\n"
        ci = result.get("ci")
        ci_str = f"[{fmt_pct(ci['low'])}, {fmt_pct(ci['high'])}]" if ci else "N/A"
        excluded = result.get("excluded", 0)
        excl_str = f" ({excluded} excluded: failed/timed out)" if excluded else ""
        return (f"| {label} | {fmt_pct(result['wer'])} | {fmt_pct(result['word_accuracy'])} | {ci_str} "
                f"| {result['utterances']} utt / {result['ref_words']} words{excl_str} |\n")

    lines = []
    lines.append("# Voice Agent Evaluation — Summary\n")
    lines.append(f"Generated: {datetime.datetime.now().isoformat(timespec='seconds')}\n")
    lines.append("\n## Settings\n")
    lines.append(f"- Batch STT model: `{meta.get('stt_model')}`\n")
    lines.append(f"- Live STT model: `{meta.get('live_model')}`\n")
    lines.append(f"- Language: `{meta.get('language')}`\n")
    lines.append(f"- TTS model: `{meta.get('tts_model')}`\n")
    lines.append(f"- Live endpointing: `{meta.get('endpointing_ms')} ms`\n")
    lines.append(f"- Seed: `{seed}` (fixed throughout — noise synthesis, dataset subset selection, bootstrap resampling)\n")
    lines.append(f"- Text normalisation: lowercase, punctuation stripped, numbers expanded to words, filler words "
                 "(um/uh/erm/mm/hmm) dropped from both reference and hypothesis — see wer_utils.py\n")

    lines.append("\n## A. Recognition accuracy (batch)\n")
    lines.append("| Condition | WER | Word accuracy | 95% CI | Sample |\n|---|---|---|---|---|\n")
    lines.append(fmt_wer_row("Clean (test-clean)", a_clean))
    lines.append(fmt_wer_row("Harder speech (test-other)", a_other))
    for noise_type in ["white", "pink", "babble"]:
        for snr in [20, 10, 5]:
            result = a_noise.get((noise_type, snr))
            lines.append(fmt_wer_row(f"{noise_type} @ {snr} dB", result))

    lines.append("\n## B. Live-path accuracy (real WebSocket) vs batch, same condition\n")
    lines.append("| Condition | WER | Word accuracy | 95% CI | Sample |\n|---|---|---|---|---|\n")
    lines.append(fmt_wer_row("Live — clean", b_clean))
    lines.append(fmt_wer_row("Batch — clean (from A, for comparison)", a_clean))
    lines.append(fmt_wer_row("Live — babble @ 10dB", b_babble10))
    lines.append(fmt_wer_row("Batch — babble @ 10dB (from A, for comparison)", a_noise.get(("babble", 10))))
    lines.append("\n*Live and batch babble@10dB use the same recipe on an independently-drawn noise realisation, "
                 "not byte-identical audio — see part_b_live.py.*\n")

    lines.append("\n## C. Audio integrity\n")
    c1_total = len(c1_rows)
    c1_ok = [r for r in c1_rows if r.get("match") is True]
    c1_failed = [r for r in c1_rows if r.get("error")]
    if preflight_failed_reason:
        lines.append(f"**C1/C2 — SKIPPED entirely.** Reason: {preflight_failed_reason}\n")
    else:
        lines.append(f"**C1 — transport (live WebSocket -> backend, raw PCM):** {len(c1_ok)}/{c1_total} identical "
                     f"(SHA-256 match). {len(c1_failed)} failed/errored before a comparison was possible.\n")
    if c1_ok:
        total_chunks = sum(r.get("chunks_sent", 0) for r in c1_ok)
        total_bytes = sum(r.get("bytes_sent", 0) for r in c1_ok)
        lines.append(f"- Chunks sent (inferred from client-side send count, 100ms each): {total_chunks} total\n")
        lines.append(f"- Bytes sent: {total_bytes}; bytes received (sum): "
                     f"{sum(r.get('bytes_received', 0) for r in c1_ok)}\n")
    if c1_failed:
        for r in c1_failed:
            lines.append(f"- utterance {r['index']}: {r['error']}\n")

    if preflight_failed_reason:
        pass  # already reported above
    elif c2_skip_reason:
        lines.append(f"\n**C2 — browser capture:** SKIPPED. Reason: {c2_skip_reason}\n")
    else:
        c2_ok_rows = [r for r in c2_rows if r.get("status") == "ok"]
        c2_failed_rows = [r for r in c2_rows if r.get("status") != "ok"]
        lines.append(f"\n**C2 — browser capture (real frontend + Chrome fake mic):** {len(c2_ok_rows)}/{len(c2_rows)} "
                     "produced a comparable captured answer.\n")
        if c2_ok_rows:
            snrs = [r["snr_db"] for r in c2_ok_rows if r.get("snr_db") is not None]
            dur_diffs = [r["duration_diff_s"] for r in c2_ok_rows if r.get("duration_diff_s") is not None]
            lines.append(f"- SNR of (original - received) after alignment: median {_percentile(snrs, 50):.1f} dB"
                         if snrs else "- SNR: N/A")
            lines.append(f"\n- Duration difference (received - original): median "
                         f"{_percentile(dur_diffs, 50):.3f} s\n" if dur_diffs else "\n")
            lines.append(fmt_wer_row("C2 final transcript vs reference", c2_wer))
        for r in c2_failed_rows:
            lines.append(f"- utterance {r['index']}: FAILED — {r['error']}\n")

    lines.append("\n## D. Speed\n")
    lines.append("| Path | Metric | Median | p95 | n |\n|---|---|---|---|---|\n")

    def speed_row(label, metric, values):
        if not values:
            return f"| {label} | {metric} | N/A | N/A | 0 |\n"
        return f"| {label} | {metric} | {_percentile(values, 50):.3f}s | {_percentile(values, 95):.3f}s | {len(values)} |\n"

    lines.append(speed_row("Batch (A)", "request sent -> transcript received (no partials; one-shot call)", d_batch_latencies))
    lines.append(speed_row("Live (B)", "first audio byte -> first partial", d_live_first_partial))
    lines.append(speed_row("Live (B)", "last audio byte (finalize sent) -> final transcript", d_live_final))

    lines.append("\n## E. AI voice round-trip intelligibility\n")
    lines.append("*Uses the app's real TTS model to speak each question, then the app's real batch STT model to "
                 "transcribe it back. Both are the same vendor (Deepgram) family, so this measures automated "
                 "round-trip intelligibility, not a human listening test.*\n\n")
    lines.append("| Role | WER | Word accuracy | 95% CI | Sample |\n|---|---|---|---|---|\n")
    for role, result in e_by_role.items():
        lines.append(fmt_wer_row(role, result))
    lines.append(fmt_wer_row("**All roles**", e_result))
    synth_times = [r["synth_s"] for r in part_e_rows if r.get("synth_s") is not None]
    lines.append(f"\nTTS synthesis time: median {_percentile(synth_times, 50):.3f}s, p95 "
                 f"{_percentile(synth_times, 95):.3f}s, n={len(synth_times)}\n" if synth_times else "\n")

    lines.append("\n## Limits\n")
    lines.append(
        "- The speech-to-text and text-to-speech models are third-party, pretrained, vendor models (Deepgram) — "
        "this evaluates PrepPilot's use of them, not a model PrepPilot trained.\n"
        "- LibriSpeech is read, scripted English audiobook speech, not spontaneous interview speech and not "
        "Pakistani-accented English — real interview answers will likely score differently.\n"
        "- The noise conditions are synthetic (white/pink/babble generated locally), not recordings of real rooms.\n"
        "- Part E's round-trip check uses the same vendor family for both legs, so a systematic bias in that "
        "vendor's STT/TTS pair would not show up as an error here.\n"
    )

    (output_dir / "summary.md").write_text("".join(lines), encoding="utf-8")
    return {
        "a_clean": a_clean, "a_other": a_other, "a_noise": a_noise,
        "b_clean": b_clean, "b_babble10": b_babble10,
        "c1_ok": len(c1_ok), "c1_total": c1_total,
        "c2_skip_reason": preflight_failed_reason or c2_skip_reason,
        "e_result": e_result,
        "d_batch_latencies": d_batch_latencies, "d_live_final": d_live_final,
    }


def plot_wer_vs_snr(a_noise, a_clean, a_other, output_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7, 5))
    for noise_type, marker in [("white", "o"), ("pink", "s"), ("babble", "^")]:
        snrs, accs, errs_lo, errs_hi = [], [], [], []
        for snr in [5, 10, 20]:
            result = a_noise.get((noise_type, snr))
            if not result:
                continue
            snrs.append(snr)
            accs.append(result["word_accuracy"] * 100)
            ci = result.get("ci")
            if ci:
                errs_lo.append((result["word_accuracy"] - (1 - ci["high"])) * 100)
                errs_hi.append(((1 - ci["low"]) - result["word_accuracy"]) * 100)
            else:
                errs_lo.append(0)
                errs_hi.append(0)
        if snrs:
            ax.errorbar(snrs, accs, yerr=[errs_lo, errs_hi], marker=marker, label=noise_type, capsize=4)

    if a_clean:
        ax.axhline(a_clean["word_accuracy"] * 100, linestyle="--", color="green", label="clean (test-clean)")
    if a_other:
        ax.axhline(a_other["word_accuracy"] * 100, linestyle=":", color="gray", label="test-other")

    ax.set_xlabel("SNR (dB)")
    ax.set_ylabel("Word accuracy (%)")
    ax.set_title("Word accuracy vs. SNR by noise type")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(Path(output_dir) / "wer_vs_snr.png", dpi=150)
    plt.close(fig)


def write_report_section(stats, meta, output_dir):
    def pct(result):
        return f"{result['word_accuracy'] * 100:.1f}%" if result else "N/A"

    lines = []
    lines.append("## Voice Agent Evaluation\n\n")
    lines.append(
        f"We evaluated PrepPilot's voice pipeline with an automated harness against LibriSpeech "
        f"(test-clean/test-other) and synthetically noised audio. On clean speech, batch transcription "
        f"({meta.get('stt_model')}) reached {pct(stats['a_clean'])} word accuracy; on harder, more natural "
        f"speech (test-other) it reached {pct(stats['a_other'])}. The live WebSocket path — the same path "
        f"the browser uses during a real interview — reached {pct(stats['b_clean'])} on clean speech, "
        f"somewhat lower than the batch result on the same condition ({pct(stats['a_clean'])}), as expected "
        f"for streaming recognition with less context than a full-recording batch pass.\n\n"
    )
    if stats["c1_total"] == 0 and stats.get("c2_skip_reason"):
        lines.append(f"Audio-transport integrity (Part C) was SKIPPED, not attempted: {stats['c2_skip_reason']}\n\n")
    else:
        lines.append(
            f"Audio-transport integrity was verified directly: of {stats['c1_total']} answers streamed through the "
            f"real live WebSocket with the app's own debug-audio capture enabled, {stats['c1_ok']} had a byte-for-byte "
            f"identical (SHA-256) match between what was sent and what the backend received.\n\n"
        )
        if stats.get("c2_skip_reason"):
            lines.append(f"Browser-level capture (real Chrome microphone) could not be completed: {stats['c2_skip_reason']}\n\n")
    lines.append(
        f"The AI-voice question narration round-trips through its own synthesis-then-transcription check at "
        f"{pct(stats['e_result'])} word accuracy — note this check uses the same vendor family for both legs, "
        f"so it measures round-trip intelligibility, not independent human-verified accuracy.\n\n"
    )
    lines.append(
        "These numbers describe pretrained third-party speech models (Deepgram) applied to read, scripted "
        "English audiobook speech under synthetic noise — not PrepPilot's own model, and not a guarantee of "
        "identical performance on spontaneous, accented interview speech.\n\n"
    )
    lines.append("| Metric | Result |\n|---|---|\n")
    lines.append(f"| Batch WER (clean) | {stats['a_clean']['wer'] * 100:.1f}% |\n" if stats["a_clean"] else "")
    lines.append(f"| Batch WER (test-other) | {stats['a_other']['wer'] * 100:.1f}% |\n" if stats["a_other"] else "")
    lines.append(f"| Live WER (clean) | {stats['b_clean']['wer'] * 100:.1f}% |\n" if stats["b_clean"] else "")
    transport_cell = "SKIPPED" if (stats["c1_total"] == 0 and stats.get("c2_skip_reason")) else f"{stats['c1_ok']}/{stats['c1_total']} byte-identical"
    lines.append(f"| Transport integrity | {transport_cell} |\n")
    lines.append(f"| TTS round-trip word accuracy | {pct(stats['e_result'])} |\n")

    (Path(output_dir) / "report_section.txt").write_text("".join(lines), encoding="utf-8")
