"""One-off: rebuild summary.md/wer_vs_snr.png/report_section.txt from an
existing run's results.csv, after a fix to report.py's own WER-filtering
logic (not a re-run of any API call — the raw reference/hypothesis/error
data already collected is untouched and correct)."""

import csv
import sys
from pathlib import Path

import report

NUMERIC_FIELDS = {"latency_s", "first_partial_s", "final_s", "chunks_sent", "bytes_sent", "noise_scale",
                  "synth_s", "bytes_received", "snr_db", "lag_samples", "duration_diff_s",
                  "original_duration_s", "received_duration_s", "snr"}
BOOL_FIELDS = {"match"}


def _coerce(row):
    out = {}
    for k, v in row.items():
        if v == "":
            out[k] = None
        elif k in BOOL_FIELDS:
            out[k] = v == "True"
        elif k in NUMERIC_FIELDS:
            try:
                out[k] = float(v)
            except ValueError:
                out[k] = None
        else:
            out[k] = v
    return out


def main(run_dir, meta):
    run_dir = Path(run_dir)
    with open(run_dir / "results.csv", newline="", encoding="utf-8") as f:
        rows = [_coerce(r) for r in csv.DictReader(f)]

    all_rows = [r for r in rows if r["part"] in ("A", "B", "E")]
    c1_rows = [r for r in rows if r["part"] == "C1"]
    c2_rows = [r for r in rows if r["part"] == "C2"]
    # C1/C2 rows need their own non-WER fields back in native types the
    # summary expects (match is already coerced above).
    preflight_failed_reason = None
    if not c1_rows and not c2_rows:
        preflight_failed_reason = "No .pcm file appeared under backend/.debug-audio/ for a probe answer. Part C requires the running backend to have been started with DEBUG_SAVE_ANSWER_AUDIO=1."

    stats = report.build_summary(all_rows, c1_rows, c2_rows, None, meta, run_dir, seed=42,
                                  preflight_failed_reason=preflight_failed_reason)
    report.plot_wer_vs_snr(stats["a_noise"], stats["a_clean"], stats["a_other"], run_dir)
    report.write_report_section(stats, meta, run_dir)
    print("Rebuilt:", run_dir)


if __name__ == "__main__":
    main(
        sys.argv[1],
        meta={"stt_model": "nova-3", "live_model": "nova-3", "language": "en-US", "tts_model": "aura-orion-en", "endpointing_ms": "100"},
    )
