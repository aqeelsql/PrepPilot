"""Entry point: python run_all.py --yes

Runs the whole voice-agent evaluation against the LOCAL backend
(http://127.0.0.1:5001) and LOCAL dev MongoDB only, using a throwaway test
user created and deleted through the app's own API. Prints the exact plan
and usage before doing anything that costs real API usage, and requires
--yes once.
"""

import argparse
import datetime
import secrets
import sys
import time
from pathlib import Path

import requests

import app_client
import part_a_accuracy
import part_b_live
import part_c_integrity
import part_e_tts_roundtrip
import report
from probe_client import AppProbe

OUTPUT_ROOT = Path(__file__).resolve().parent / "reports" / "voice_eval"
BACKEND_HEALTH_URL = "http://127.0.0.1:5001/api/health"
FRONTEND_URL = "http://localhost:3000"

# ---- shrunk sizes (per your "shrink the test size" instruction) -----------
SIZES = dict(
    part_a_clean=60, part_a_other=60, part_a_noise_base=20,  # -> 60+60+180 = 300 batch calls
    part_b_clean=20, part_b_noisy=20,                          # -> 40 live-socket streams
    part_c1=15, part_c2=5,                                      # -> 15 transport + 5 browser
    part_e_per_role=5,                                          # -> 25 TTS + 25 batch STT
)
SEED = 42


def print_plan():
    a_total = SIZES["part_a_clean"] + SIZES["part_a_other"] + SIZES["part_a_noise_base"] * 9
    print("=" * 70)
    print("VOICE AGENT EVALUATION — PLAN (shrunk size)")
    print("=" * 70)
    print(f"Part A (batch accuracy):  {SIZES['part_a_clean']} clean + {SIZES['part_a_other']} test-other + "
          f"{SIZES['part_a_noise_base']} base utterances x 9 noise cells = {a_total} batch Deepgram calls")
    print(f"Part B (live accuracy):   {SIZES['part_b_clean']} clean + {SIZES['part_b_noisy']} babble@10dB "
          f"= {SIZES['part_b_clean'] + SIZES['part_b_noisy']} live-WebSocket streams, 0 DB writes, 0 LLM calls")
    print(f"Part C1 (transport):      {SIZES['part_c1']} live streams + {SIZES['part_c1']} answer submissions "
          f"(= {SIZES['part_c1']} extra batch calls + {SIZES['part_c1']} evaluator/LLM calls, unavoidable side effect)")
    print(f"Part C2 (browser):        {SIZES['part_c2']} real-Chrome recordings (same side effects as C1, x{SIZES['part_c2']})")
    print(f"Part E (TTS round-trip):  {SIZES['part_e_per_role'] * 5} questions (5 roles) = "
          f"{SIZES['part_e_per_role'] * 5} TTS calls + {SIZES['part_e_per_role'] * 5} batch calls, reused from the "
          "existing local DB (0 new question-generation calls)")
    print(f"New sessions / question-gen LLM calls: 1 (reused across C1+C2)")
    print(f"Total evaluator (Groq) calls: {SIZES['part_c1'] + SIZES['part_c2']} (unavoidable side effect of C1/C2 "
          "only — A/B/E bypass the answer-submission flow entirely)")
    print("LibriSpeech test-clean/test-other: fetched via HF `datasets` streaming, cached under "
          "voice_eval/data/ (gitignored). No dollar cost estimate is invented here — check these exact counts "
          "against your own Deepgram/Groq plan.")
    print("=" * 70)


def wait_for_url(url, timeout_s=5):
    try:
        requests.get(url, timeout=timeout_s)
        return True
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--skip-c2", action="store_true", help="Skip the Playwright browser-capture test")
    args = parser.parse_args()

    print_plan()
    if not args.yes:
        print("\nRe-run with --yes to actually execute this plan.")
        sys.exit(0)

    if not wait_for_url(BACKEND_HEALTH_URL):
        print(f"\nERROR: backend not reachable at {BACKEND_HEALTH_URL}. Start it (`py run.py` in backend/) and re-run.")
        sys.exit(1)

    timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    output_dir = OUTPUT_ROOT / timestamp
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / "run.log"
    log_file = open(log_path, "w", encoding="utf-8")

    def log(msg):
        print(msg)
        log_file.write(msg + "\n")
        log_file.flush()

    email = f"voice-eval-{secrets.token_hex(4)}@example.com"
    log(f"[run_all] Creating throwaway test user {email} ...")
    token = app_client.register_and_verify(email, "VoiceEval!2026", "Voice Eval Test User")
    log("[run_all] Test user ready.")

    probe = AppProbe()
    config = probe.call(op="config")
    probe.close()
    meta = {
        "stt_model": config.get("sttModel"), "live_model": config.get("liveModel"),
        "language": config.get("language"), "tts_model": config.get("ttsModel"),
        "endpointing_ms": config.get("endpointingMs"),
    }
    log(f"[run_all] Live backend config: {meta}")

    all_rows = []
    c1_rows, c2_rows, c2_skip_reason, preflight_failed_reason = [], [], None, None

    try:
        log("\n--- Part A: batch recognition accuracy ---")
        a_result = part_a_accuracy.run(
            clean_n=SIZES["part_a_clean"], other_n=SIZES["part_a_other"],
            noise_base_n=SIZES["part_a_noise_base"], seed=SEED, log=log,
        )
        all_rows.extend(a_result["rows"])

        log("\n--- Part B: live-path accuracy ---")
        b_result = part_b_live.run(
            clean_n=SIZES["part_b_clean"], noisy_n=SIZES["part_b_noisy"], seed=SEED, log=log, token=token,
        )
        all_rows.extend(b_result["rows"])

        log("\n--- Part C: audio integrity ---")
        frontend_up = wait_for_url(FRONTEND_URL)
        if not frontend_up:
            log(f"[Part C] Frontend not reachable at {FRONTEND_URL} — C2 (browser capture) will be skipped; "
                "C1 (transport) doesn't need it and still runs.")
        c_result = part_c_integrity.run(
            part_c1_n=SIZES["part_c1"],
            part_c2_n=0 if (args.skip_c2 or not frontend_up) else SIZES["part_c2"],
            base_url=FRONTEND_URL, log=log, token=token, seed=SEED,
        )
        c1_rows = c_result["c1_rows"]
        c2_rows = c_result["c2_rows"]
        c2_skip_reason = c_result.get("c2_skip_reason") or ("Frontend not reachable" if not frontend_up else None)
        preflight_failed_reason = c_result.get("preflight_failed_reason")

        log("\n--- Part E: AI voice round-trip intelligibility ---")
        e_result = part_e_tts_roundtrip.run(per_role=SIZES["part_e_per_role"], seed=SEED, log=log)
        all_rows.extend(e_result["rows"])
        meta["tts_model"] = e_result.get("tts_model") or meta["tts_model"]

    finally:
        log("\n[run_all] Cleaning up: deleting throwaway test user and its debug-audio folder...")
        try:
            app_client.delete_account(token)
            log("[run_all] Test user deleted.")
        except Exception as error:
            log(f"[run_all] WARNING: could not delete test user: {error}")
        try:
            import shutil

            session_id = locals().get("c_result", {}).get("session_id", "") if "c_result" in locals() else ""
            debug_dir = Path(__file__).resolve().parents[2] / ".debug-audio" / session_id
            if session_id and debug_dir.exists():
                shutil.rmtree(debug_dir)
                log(f"[run_all] Removed {debug_dir}")
        except Exception as error:
            log(f"[run_all] WARNING: could not remove debug-audio folder: {error}")

    log("\n--- Building report ---")
    stats = report.build_summary(
        all_rows, c1_rows, c2_rows, c2_skip_reason, meta, output_dir, seed=SEED,
        preflight_failed_reason=preflight_failed_reason,
    )
    report.plot_wer_vs_snr(stats["a_noise"], stats["a_clean"], stats["a_other"], output_dir)
    report.write_report_section(stats, meta, output_dir)

    log(f"\n{'=' * 70}\nDONE. Output: {output_dir}\n{'=' * 70}")
    log_file.close()
    print(f"\nFiles written to: {output_dir}")


if __name__ == "__main__":
    main()
