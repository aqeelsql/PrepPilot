"""Launches app_probe.py under the app's OWN venv (backend/.venv) as a
long-lived subprocess and talks newline-delimited JSON to it. Lets the
orchestrator (running under voice_eval's own venv/Python) call the app's
real batch-STT/TTS functions without any cross-venv import.

A single Deepgram batch call was observed (during this evaluation's own
dry runs) to occasionally hang far past its normal ~3-7s latency with no
error and no CPU activity — stt_engine.py's Deepgram REST client has no
configured timeout (unlike judge.py/evaluator.py's clients, which do set
one), so a network/API stall there has nothing to bound it. That's a real
observation about the app, reported separately — not something this
script changes. What this script DOES do is make sure one such stall
can't block the whole evaluation run forever: every call() has its own
timeout, read on a background thread so the main thread is never stuck on
a blocking readline(), and a timed-out probe is torn down and replaced
rather than reused (its Deepgram client/connection may be in a bad state).
"""

import json
import queue
import subprocess
import sys
import threading
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
APP_PYTHON = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
PROBE_SCRIPT = Path(__file__).resolve().parent / "app_probe.py"
DEFAULT_TIMEOUT_S = 30


class AppProbe:
    def __init__(self, call_timeout_s=DEFAULT_TIMEOUT_S):
        self.call_timeout_s = call_timeout_s
        self._generation = 0
        self._start()

    def _start(self):
        if not APP_PYTHON.exists():
            raise FileNotFoundError(f"App venv python not found at {APP_PYTHON}")
        self._generation += 1
        generation = self._generation
        self.proc = subprocess.Popen(
            [str(APP_PYTHON), str(PROBE_SCRIPT)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", bufsize=1,
        )
        self._lines = queue.Queue()
        # Bind this thread to THIS generation's own proc/queue as local
        # variables, not self.proc/self._lines — a prior generation's
        # reader thread (still unwinding after its process was killed on
        # timeout) must never be able to write into a NEW generation's
        # queue just because `self` is shared. That exact race was
        # silently corrupting results: a killed probe's late EOF sentinel
        # landed in the replacement probe's queue and got consumed by the
        # very next (otherwise-healthy) call, which then looked like it
        # had also timed out after only a fraction of a second.
        self._reader = threading.Thread(target=self._pump_stdout, args=(self.proc, self._lines, generation), daemon=True)
        self._reader.start()
        ready = self._read_line(self._lines, timeout_s=15)
        if ready is None or not ready.get("ok"):
            raise RuntimeError(f"Probe failed to start: {ready}")

    @staticmethod
    def _pump_stdout(proc, lines_queue, generation):
        try:
            for line in proc.stdout:
                lines_queue.put(line)
        except Exception:
            pass
        lines_queue.put(None)  # sentinel: stdout closed (process exited) — this generation's queue only

    @staticmethod
    def _read_line(lines_queue, timeout_s):
        try:
            line = lines_queue.get(timeout=timeout_s)
        except queue.Empty:
            return None  # timed out — caller decides what that means
        if not line:
            return None  # stdout closed / process died
        return json.loads(line)

    def _hard_restart(self):
        try:
            self.proc.kill()
        except Exception:
            pass
        self._start()

    def call(self, **req):
        lines_queue = self._lines  # snapshot before the write, in case of a concurrent restart
        try:
            self.proc.stdin.write(json.dumps(req) + "\n")
            self.proc.stdin.flush()
        except Exception as error:
            self._hard_restart()
            return {"ok": False, "error": f"probe pipe broken, restarted: {error}"}

        resp = self._read_line(lines_queue, timeout_s=self.call_timeout_s)
        if resp is None:
            op = req.get("op")
            self._hard_restart()  # don't reuse a probe whose in-flight call never returned
            return {"ok": False, "error": f"probe call (op={op}) timed out after {self.call_timeout_s}s — probe restarted"}
        return resp

    def close(self):
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


if __name__ == "__main__":
    probe = AppProbe()
    print(probe.call(op="config"), file=sys.stderr)
    probe.close()
