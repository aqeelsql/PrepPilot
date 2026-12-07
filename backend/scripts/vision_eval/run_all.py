"""Entry point: python run_all.py --yes

Runs the whole vision-module evaluation against the LOCAL backend/frontend
and LOCAL dev MongoDB only, using throwaway test users created and deleted
through the app's own API. Prints the plan before anything, requires
--yes once. Target total run time: ~30 minutes or less.
"""

import argparse
import datetime
import sys
from pathlib import Path

import config
import part_a_classification
import part_c_posture
import part_d_robustness
import part_e_integrity
import report

REPO_ROOT = Path(__file__).resolve().parent
OUTPUT_ROOT = REPO_ROOT / "reports" / "vision_eval"


def print_plan():
    print("=" * 70)
    print("VISION MODULE EVALUATION — PLAN")
    print("=" * 70)
    print("Part A (classification): 200 CelebA images (smile) + 200 closed-open-eyes images, "
          "classified at the app's real SMILE_THRESHOLD / EYE_BLINK_THRESHOLD. No API cost — "
          "local MediaPipe inference only.")
    print("Part B (head pose): SKIPPED — no small, directly degree-labelled, non-gated dataset "
          "reachable (see summary.md).")
    print("Part C (posture known-shift): 20 images x 3 shifts x 3 scales = 120 local classifications.")
    print("Part D (robustness): 100 images x 3 darkness x 3 occlusion = 900 local classifications.")
    print("Part E (integrity): 3 short synthetic test videos through the REAL frontend + REAL "
          "backend (1 throwaway session per video, deleted after).")
    print("Part F (speed): derived from Part A's own per-frame timings, no extra cost.")
    print("Datasets: Hugging Face `datasets` streaming (huggan/CelebA-faces-with-attributes, "
          "MichalMlodawski/closed-open-eyes), cached under data/ (gitignored). No dollar cost — "
          "everything here is local inference, no paid API calls.")
    print("=" * 70)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()

    print_plan()
    if not args.yes:
        print("\nRe-run with --yes to actually execute this plan.")
        sys.exit(0)

    config.require_main_repo()

    timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    output_dir = OUTPUT_ROOT / timestamp
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / "run.log"
    log_file = open(log_path, "w", encoding="utf-8")

    def log(msg):
        print(msg)
        log_file.write(msg + "\n")
        log_file.flush()

    log("\n--- Part A: classification ---")
    part_a = part_a_classification.run(n_per_class=100, log=log)

    log("\n--- Part C: posture-drift known-input test ---")
    part_c = part_c_posture.run(n_images=20, log=log)

    log("\n--- Part D: robustness ---")
    part_d = part_d_robustness.run(n_images=100, log=log)

    log("\n--- Part E: integrity (real frontend + backend) ---")
    part_e = part_e_integrity.run(log=log)

    log("\n--- Building report ---")
    stats = report.build_summary(part_a, part_c, part_d, part_e, output_dir, seed=config.SEED)
    report.plot_roc(stats, output_dir)
    report.plot_robustness(part_d, output_dir)
    section_text = report.write_report_section(stats, output_dir)
    report.update_top_level_results(section_text, output_dir, REPO_ROOT)

    log(f"\n{'=' * 70}\nDONE. Output: {output_dir}\n{'=' * 70}")
    log_file.close()
    print(f"\nFiles written to: {output_dir}")
    print(f"Top-level results: {REPO_ROOT / 'VISION_EVAL_RESULTS.md'}")


if __name__ == "__main__":
    main()
