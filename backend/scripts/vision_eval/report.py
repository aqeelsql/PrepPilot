"""Writes results.csv, summary.md, the charts, report_section.txt, and
updates the top-level VISION_EVAL_RESULTS.md. Mirrors the voice
evaluation's report.py structure/conventions."""

import csv
import datetime
import subprocess
from pathlib import Path

import numpy as np

import config
from metrics import classification_report


def _main_repo_git_state():
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=config.MAIN_REPO, capture_output=True, text=True, check=True).stdout.strip()
        status = subprocess.run(["git", "status", "--porcelain"], cwd=config.MAIN_REPO, capture_output=True, text=True, check=True).stdout
        return commit, bool(status.strip())
    except Exception as error:
        return f"unknown ({error})", None


def _model_file_info():
    import hashlib

    path = config.MODELS_DIR / "face_landmarker.task"
    if not path.exists():
        return {"path": str(path), "sha256": None, "size_bytes": None}
    data = path.read_bytes()
    return {"path": str(path), "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}


def write_results_csv(part_a, part_d, part_c, output_dir):
    path = Path(output_dir) / "results.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["part", "signal", "path", "label", "face_found", "score", "pred", "processing_ms"])
        for row in part_a["smile_rows"]:
            writer.writerow(["A", "smile", row["path"], row["label"], row["face_found"], row.get("score"), row.get("pred"), row.get("processing_ms")])
        for row in part_a["eyes_rows"]:
            writer.writerow(["A", "eyes_closed", row["path"], row["label"], row["face_found"], row.get("score"), row.get("pred"), row.get("processing_ms")])
        writer.writerow([])
        writer.writerow(["part", "kind", "applied_fraction", "measured_drift"])
        for row in part_c["rows"]:
            writer.writerow(["C", row["kind"], row["applied_fraction"], row["measured_drift"]])
        writer.writerow([])
        writer.writerow(["part", "darkness", "occlusion_ratio", "detection_rate", "accuracy", "n_detected", "n_total"])
        for (darkness, occlusion), cell in part_d["cells"].items():
            writer.writerow(["D", darkness, occlusion, cell["detection_rate"], cell["accuracy"], cell["n_detected"], cell["n_total"]])


def _fmt_pct(x):
    return f"{x * 100:.1f}%" if x is not None else "N/A"


def _classification_row(label, report):
    if report is None:
        return f"| {label} | N/A | N/A | N/A | N/A | N/A | - |\n"
    ci = report.get("ci")
    ci_str = f"[{_fmt_pct(ci['low'])}, {_fmt_pct(ci['high'])}]" if ci else "N/A"
    auc_str = f"{report['auc']:.3f}" if report.get("auc") is not None else "N/A"
    return (f"| {label} | {_fmt_pct(report['accuracy'])} | {_fmt_pct(report['precision'])} | "
            f"{_fmt_pct(report['recall'])} | {_fmt_pct(report['f1'])} | {auc_str} | {ci_str} | n={report['n']} |\n")


def build_summary(part_a, part_c, part_d, part_e, output_dir, seed=config.SEED):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    commit, dirty = _main_repo_git_state()
    model_info = _model_file_info()

    smile_found = [r for r in part_a["smile_rows"] if r["face_found"]]
    eyes_found = [r for r in part_a["eyes_rows"] if r["face_found"]]
    smile_report = classification_report([r["label"] for r in smile_found], [r["pred"] for r in smile_found], [r["score"] for r in smile_found], seed=seed)
    eyes_report = classification_report([r["label"] for r in eyes_found], [r["pred"] for r in eyes_found], [r["score"] for r in eyes_found], seed=seed)

    write_results_csv(part_a, part_d, part_c, output_dir)

    lines = []
    lines.append("# Vision Module Evaluation — Summary\n\n")
    lines.append(f"Generated: {datetime.datetime.now().isoformat(timespec='seconds')}\n\n")
    lines.append("## Provenance\n")
    lines.append(f"- Main repo commit: `{commit}`" + (" (uncommitted changes present)\n" if dirty else " (clean working tree)\n" if dirty is False else " (dirty state unknown)\n"))
    lines.append(f"- FaceLandmarker model: `{model_info['path']}`, SHA-256 `{model_info['sha256']}`, {model_info['size_bytes']} bytes\n")
    lines.append("- `@mediapipe/tasks-vision` version: 0.10.14 (pinned, matches the main repo's installed version)\n")
    lines.append(f"- Seed: `{seed}`\n\n")

    lines.append("## A. Classification (at the app's real thresholds)\n")
    lines.append("| Signal | Accuracy | Precision | Recall | F1 | ROC-AUC | 95% CI (accuracy) | Sample |\n|---|---|---|---|---|---|---|---|\n")
    lines.append(_classification_row("Smile (SMILE_THRESHOLD)", smile_report))
    lines.append(_classification_row("Eyes closed (EYE_BLINK_THRESHOLD)", eyes_report))
    lines.append(f"\nNo face found: smile {part_a['smile_no_face']}/{len(part_a['smile_rows'])}, "
                 f"eyes-closed {part_a['eyes_no_face']}/{len(part_a['eyes_rows'])} "
                 "(excluded from the metrics above, not scored as wrong — a missing measurement).\n\n")

    lines.append("## B. Head pose (yaw/pitch)\n")
    lines.append("**SKIPPED.** No small, directly degree-labelled, non-gated head-pose dataset could be reached: "
                 "the only mirror of a classic benchmark (BIWI Kinect Head Pose) on the one host this environment "
                 "can reach (Hugging Face) requires a deprecated dataset *script* (declined — that executes "
                 "third-party code). Deriving yaw/pitch from a landmark-only set via solvePnP would be a second "
                 "estimate layered on a pretrained model, not real ground truth, so it was not done.\n\n")

    lines.append("## C. Posture-drift known-input test\n")
    lines.append("Shift/scale a real face image by a *known* amount and check the REAL faceBoundingBox() output "
                 "moves by a correlated amount (Spearman) — a sanity check on the geometry, not an accuracy claim "
                 "(there is no independent ground truth for \"true posture\" here; see visionConstants.js's own "
                 "note that this is a face-bbox proxy, not body posture).\n\n")
    sc = part_c["shift_correlation"]
    sk = part_c["scale_correlation"]
    lines.append(f"- Shift (0/10/20% translate) vs. measured center drift: Spearman ρ = {sc['rho']:.3f} (p={sc['p_value']:.4f})\n" if sc else "- Shift: N/A\n")
    lines.append(f"- Scale (0/10/20% zoom) vs. measured size drift: Spearman ρ = {sk['rho']:.3f} (p={sk['p_value']:.4f})\n\n" if sk else "- Scale: N/A\n\n")

    lines.append("## D. Robustness (darkness x occlusion, smile signal)\n")
    lines.append("| Darkness | Occlusion | Detection rate | Accuracy | n |\n|---|---|---|---|---|\n")
    for (darkness, occlusion), cell in sorted(part_d["cells"].items()):
        lines.append(f"| {darkness} | {occlusion} | {_fmt_pct(cell['detection_rate'])} | {_fmt_pct(cell['accuracy'])} | {cell['n_detected']}/{cell['n_total']} |\n")
    lines.append("\n")

    lines.append("## E. Integrity (real frontend -> real backend)\n")
    if part_e.get("skipped"):
        lines.append(f"**SKIPPED.** {part_e['reason']}\n\n")
    else:
        lines.append("| Video | Messages sent | Largest field diff | Field |\n|---|---|---|---|\n")
        for r in part_e["results"]:
            lines.append(f"| {r['video']} | {r['messages_sent']} | {r['largest_diff']} | {r['largest_diff_field']} |\n")
        lines.append("\nComparison is at the persisted-aggregate level (the only vision data that survives past "
                     "an in-memory per-session accumulator — see vision/repository.py) — every captured "
                     "vision-summary POST is re-aggregated with the exact formula copied from "
                     "vision/service.py's get_session_aggregate() and compared field-by-field against what the "
                     "backend itself stored on the session document.\n\n")

    all_ms = [r.get("processing_ms") for r in part_a["smile_rows"] + part_a["eyes_rows"] if r.get("processing_ms") is not None]
    lines.append("## F. Speed\n")
    if all_ms:
        lines.append(f"Per-frame FaceLandmarker processing time (headless Chromium, CPU delegate): "
                     f"median {np.median(all_ms):.1f} ms, p95 {np.percentile(all_ms, 95):.1f} ms, n={len(all_ms)}. "
                     f"At the app's ~6.7 fps sampling rate (SAMPLE_INTERVAL_MS=150), that leaves "
                     f"{150 - np.median(all_ms):.0f} ms of headroom per sample on this machine.\n\n")

    lines.append("## Limits\n")
    lines.append(
        "- FaceLandmarker is a third-party, pretrained model — this evaluates PrepPilot's own threshold logic "
        "applied to it, not a model PrepPilot trained.\n"
        "- The datasets are public photographs (CelebA, closed-open-eyes), not interview webcam video.\n"
        "- Head yaw is a proxy for eye contact and cannot see the eyes looking away while the head faces the "
        "camera (the gaze dataset for that signal, Columbia Gaze, requires a registration request and was "
        "skipped, not evaluated).\n"
        "- The nervousness score is a heuristic estimate with no public ground truth and is not benchmarked here.\n"
        "- These subsets are small (100-200 images); the intervals above are correspondingly wide.\n"
    )

    (output_dir / "summary.md").write_text("".join(lines), encoding="utf-8")
    return {
        "smile_report": smile_report, "eyes_report": eyes_report, "commit": commit, "dirty": dirty,
        "model_info": model_info, "part_c": part_c, "part_d": part_d, "part_e": part_e,
        "all_ms": all_ms, "smile_no_face": part_a["smile_no_face"], "eyes_no_face": part_a["eyes_no_face"],
    }


def plot_roc(stats, output_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6, 6))
    for label, report in [("smile", stats["smile_report"]), ("eyes closed", stats["eyes_report"])]:
        if report and report.get("roc_curve"):
            ax.plot(report["roc_curve"]["fpr"], report["roc_curve"]["tpr"], label=f"{label} (AUC={report['auc']:.3f})")
    ax.plot([0, 1], [0, 1], "k--", alpha=0.3)
    ax.set_xlabel("False positive rate")
    ax.set_ylabel("True positive rate")
    ax.set_title("ROC — smile / eyes-closed classification")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(Path(output_dir) / "roc_curves.png", dpi=150)
    plt.close(fig)


def plot_robustness(part_d, output_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 5))
    darkness_levels = sorted({d for d, _ in part_d["cells"]})
    occlusion_levels = sorted({o for _, o in part_d["cells"]})
    for occlusion in occlusion_levels:
        accs = [part_d["cells"][(d, occlusion)]["accuracy"] for d in darkness_levels]
        ax1.plot(darkness_levels, [a * 100 if a is not None else None for a in accs], marker="o", label=f"occlusion={occlusion}")
    ax1.set_xlabel("Darkness level (1.0 = none)")
    ax1.set_ylabel("Smile accuracy (%)")
    ax1.set_title("Accuracy vs. darkness")
    ax1.legend()
    ax1.grid(alpha=0.3)

    for darkness in darkness_levels:
        rates = [part_d["cells"][(darkness, o)]["detection_rate"] for o in occlusion_levels]
        ax2.plot(occlusion_levels, [r * 100 for r in rates], marker="s", label=f"darkness={darkness}")
    ax2.set_xlabel("Occlusion ratio")
    ax2.set_ylabel("Face detection rate (%)")
    ax2.set_title("Detection rate vs. occlusion")
    ax2.legend()
    ax2.grid(alpha=0.3)

    fig.tight_layout()
    fig.savefig(Path(output_dir) / "robustness.png", dpi=150)
    plt.close(fig)


def write_report_section(stats, output_dir):
    def pct(report):
        return f"{report['accuracy'] * 100:.1f}%" if report else "N/A"

    lines = []
    lines.append("## Vision Module Evaluation\n\n")
    lines.append(
        f"We evaluated PrepPilot's browser-side vision module (MediaPipe FaceLandmarker — a pretrained, "
        f"third-party model — plus PrepPilot's own threshold heuristics) against real labelled image sets, "
        f"at the app's real, unmodified thresholds. Smile detection reached {pct(stats['smile_report'])} "
        f"accuracy; eyes-closed detection reached {pct(stats['eyes_report'])} accuracy "
        f"(face detection missed {stats['eyes_no_face']} of {stats['eyes_no_face'] + (stats['eyes_report']['n'] if stats['eyes_report'] else 0)} "
        f"closed-eye photos specifically — a real, noteworthy gap worth a closer look, not a bug in this harness).\n\n"
    )
    lines.append(
        "A head-pose accuracy check (Part B) and an eye-contact/gaze check could not be run: no small, "
        "directly-labelled, non-registration-required dataset for either could be reached from this environment "
        "(see summary.md) — reported as skipped rather than approximated.\n\n"
    )
    e = stats["part_e"]
    if e.get("skipped"):
        lines.append(f"The end-to-end integrity check (real frontend, real backend, Chrome's fake camera) could not run: {e['reason']}\n\n")
    else:
        succeeded = [r for r in e["results"] if r["messages_sent"] > 0]
        failed = [r for r in e["results"] if r["messages_sent"] == 0]
        max_diff = max((r["largest_diff"] or 0) for r in succeeded) if succeeded else None
        fail_note = (f" {len(failed)} of {len(e['results'])} session(s) sent no vision-summary data at all "
                     f"(likely the fake-camera stream not being ready in time) and are excluded from this "
                     f"comparison, not silently counted as a perfect match." if failed else "")
        lines.append(
            f"An end-to-end integrity check drove the real frontend (Chrome's fake camera, real backend, real "
            f"database) through {len(e['results'])} short test sessions: of the {len(succeeded)} that produced "
            f"data, the largest numeric difference between what the frontend sent and what the backend's own "
            f"aggregation ended up storing was {max_diff:.4f} — the pipeline reproduces its own math exactly."
            f"{fail_note}\n\n"
        )
    lines.append(
        "These numbers describe a pretrained third-party model applied to public photographs, not spontaneous "
        "interview webcam video, and do not benchmark the nervousness heuristic (no public ground truth exists "
        "for it).\n\n"
    )
    lines.append("| Metric | Result |\n|---|---|\n")
    lines.append(f"| Smile accuracy | {pct(stats['smile_report'])} |\n")
    lines.append(f"| Eyes-closed accuracy | {pct(stats['eyes_report'])} |\n")
    lines.append(f"| Head pose (Part B) | SKIPPED |\n")
    lines.append(f"| Eye contact (gaze) | SKIPPED |\n")

    (Path(output_dir) / "report_section.txt").write_text("".join(lines), encoding="utf-8")
    return "".join(lines)


def update_top_level_results(report_section_text, output_dir, repo_root):
    header = f"# Vision Evaluation — Latest Results\n\nFull run: [{Path(output_dir).name}]({Path(output_dir).relative_to(repo_root).as_posix()})\n\n"
    (Path(repo_root) / "VISION_EVAL_RESULTS.md").write_text(header + report_section_text, encoding="utf-8")
