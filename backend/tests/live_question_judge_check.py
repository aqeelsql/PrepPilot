"""Live check of the question judge against the real Groq API (dev only; NOT
a unit test). Self-throttles under the 8,000 tokens/minute limit per model
and reports how many of the 1,000 daily requests it used.

Run from backend/:
  py tests/live_question_judge_check.py [JUDGE_MODEL] [PARTS]
  e.g.  py tests/live_question_judge_check.py openai/gpt-oss-20b A
        py tests/live_question_judge_check.py openai/gpt-oss-120b ABC

Parts: A = 30 labelled questions (accuracy + judge latency)
       B = real loop, 20 generations (attempts needed + added time)
       C = the same 20 generations with QUESTION_JUDGE_ENABLED=false
"""

import collections
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.modules.question_gen import judge  # noqa: E402
from app.modules.question_gen import service as generator  # noqa: E402

TOKENS_PER_MIN_LIMIT = 7000  # under Groq's 8,000 TPM per model, with margin
EST_TOKENS_PER_CALL = 900
_window = collections.defaultdict(collections.deque)  # model -> (time, tokens)
_requests = collections.Counter()
_slept = [0.0]  # throttle waits, excluded from every reported latency


def _throttle(model, headroom=EST_TOKENS_PER_CALL):
    window = _window[model]
    while True:
        now = time.monotonic()
        while window and now - window[0][0] > 60:
            window.popleft()
        if sum(tokens for _, tokens in window) + headroom <= TOKENS_PER_MIN_LIMIT:
            return
        wait = 60 - (now - window[0][0]) + 0.1
        _slept[0] += wait
        time.sleep(wait)


def _metered(create):
    def wrapper(*args, **kwargs):
        model = kwargs.get("model")
        _throttle(model)
        _requests[model] += 1
        try:
            response = create(*args, **kwargs)
        except Exception:
            _window[model].append((time.monotonic(), EST_TOKENS_PER_CALL))
            raise
        _window[model].append((time.monotonic(), getattr(response.usage, "total_tokens", EST_TOKENS_PER_CALL) or EST_TOKENS_PER_CALL))
        return response
    return wrapper


judge._client.chat.completions.create = _metered(judge._client.chat.completions.create)
generator.client.chat.completions.create = _metered(generator.client.chat.completions.create)
records = []
judge.repository.log_question_judgement = records.append
judge.repository.log_llm_usage = lambda entry: None

COMBOS = {
    "backend": (
        "Backend Developer",
        "We are hiring a backend developer to build payment services. Requirements: Python, PostgreSQL, Kafka event "
        "streaming, REST API design, Docker and Kubernetes deployment, writing unit and integration tests.",
        "Built a payment reconciliation service in Django and PostgreSQL during an internship at FinPay. Final-year "
        "project: traffic sign recognition with CNNs in PyTorch. BSc Computer Science. Hobbies: chess, hiking.",
    ),
    "analyst": (
        "Data Analyst",
        "Data analyst for an e-commerce team. Requirements: advanced SQL, Excel, Tableau dashboards, A/B testing, "
        "weekly stakeholder reporting on revenue and conversion.",
        "Built a sales dashboard in Power BI during a retail internship. University project analysing COVID-19 data "
        "with pandas. BBA in Business Analytics. Plays guitar.",
    ),
    "frontend": (
        "Frontend Developer",
        "",
        "Built a React e-commerce storefront with Redux. Contributed accessibility fixes to an open-source UI "
        "library. BSc Software Engineering. Enjoys photography.",
    ),
}

# (combo, label, kind, question). label True = should pass.
LABELLED = [
    ("backend", True, "JD", "How would you design a Kafka consumer that processes payment events exactly once?"),
    ("backend", True, "JD", "How do you version a REST API without breaking existing clients?"),
    ("backend", True, "resume", "In your Django payment reconciliation service, how did you detect mismatched transactions?"),
    ("backend", True, "multi-source", "How would you migrate the PostgreSQL schema of your reconciliation service without downtime?"),
    ("backend", True, "role", "How do you decide between a relational database and a document store for a new service?"),
    ("analyst", True, "JD", "How would you design an A/B test to measure the impact of a new checkout button?"),
    ("analyst", True, "JD", "Which chart types would you use in a Tableau dashboard for weekly revenue by region, and why?"),
    ("analyst", True, "resume", "What insights did your Power BI sales dashboard surface during your retail internship?"),
    ("analyst", True, "resume", "How did you handle missing values in your COVID-19 data analysis with pandas?"),
    ("analyst", True, "role", "How do you explain a statistically significant but very small effect to a non-technical stakeholder?"),
    ("frontend", True, "resume", "How did you structure the Redux state in your React e-commerce storefront?"),
    ("frontend", True, "resume", "How did you verify the accessibility fixes you contributed to the open-source UI library?"),
    ("frontend", True, "role", "How would you reduce the initial load time of a large single-page application?"),
    ("frontend", True, "role", "When would you choose CSS Grid over Flexbox for a page layout?"),
    ("frontend", True, "role", "How do you prevent unnecessary re-renders in a React component tree?"),
    ("backend", False, "hobby", "What is your favourite chess opening and why do you like it?"),
    ("backend", False, "generic HR", "Where do you see yourself in five years?"),
    ("backend", False, "multi-question", "What is Kafka? Also explain Kubernetes pods, and list three REST verbs."),
    ("backend", False, "random", "How would you plan the seating chart for a wedding with 200 guests?"),
    ("backend", False, "off-role resume item", "How did you tune the CNN architecture in your traffic sign recognition project?"),
    ("analyst", False, "hobby", "Which songs do you enjoy playing most on the guitar?"),
    ("analyst", False, "generic HR", "What is your greatest weakness?"),
    ("analyst", False, "wrong role", "How would you configure a Kubernetes ingress controller for TLS termination?"),
    ("analyst", False, "random", "What is the capital of Australia?"),
    ("analyst", False, "multi-question", "Explain SQL joins, then describe Tableau, and finally tell me about A/B testing."),
    ("frontend", False, "hobby", "Which camera do you use for your photography?"),
    ("frontend", False, "generic HR", "Why do you want to work for our company?"),
    ("frontend", False, "wrong role", "How would you prepare a company's quarterly tax filing?"),
    ("frontend", False, "multi-question", "What is React? What is Redux? What is CSS?"),
    ("frontend", False, "random", "How many planets are in the solar system?"),
]


def pct(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, round(p / 100 * (len(values) - 1)))] if values else None


def part_a():
    print(f"\n== A. 30 labelled questions, judge model {judge.QUESTION_JUDGE_MODEL} ==")
    misses = {True: [], False: []}
    latencies, fail_open = [], []
    for combo, label, kind, question in LABELLED:
        role, jd, resume = COMBOS[combo]
        _throttle(judge.QUESTION_JUDGE_MODEL)  # wait here, outside the measured call
        result = judge.judge_question(role, jd, resume, question)
        latencies.append(result["judge_ms"])
        if result["error"]:
            fail_open.append((question, result["error"]))
            continue
        if result["passed"] != label:
            misses[label].append((kind, question, result["reason"]))
    good = sum(1 for _c, label, _k, _q in LABELLED if label)
    print(f"good passed: {good - len(misses[True])}/{good}   bad rejected: {len(LABELLED) - good - len(misses[False])}/{len(LABELLED) - good}   fail-open: {len(fail_open)}")
    for label, items in misses.items():
        for kind, question, reason in items:
            print(f"  MISS ({'good rejected' if label else 'bad passed'}, {kind}): {question}  -> {reason}")
    for question, error in fail_open:
        print(f"  FAIL-OPEN ({error}): {question}")
    print(f"judge_ms p50={pct(latencies, 50)} p95={pct(latencies, 95)} max={max(latencies)}")
    return misses


def generations(enabled):
    os.environ["QUESTION_JUDGE_ENABLED"] = "true" if enabled else "false"
    plan = [name for _ in range(7) for name in COMBOS][:20]
    history = collections.defaultdict(list)
    rows = []
    for index, combo in enumerate(plan):
        role, jd, resume = COMBOS[combo]
        records.clear()
        for model in {judge.QUESTION_JUDGE_MODEL, generator.GROQ_MODEL}:
            _throttle(model, headroom=3000)
        slept_before = _slept[0]
        started = time.perf_counter()
        question = judge.generate_checked_question(role, jd, history[combo], resume, "", session_id=f"live-{combo}", question_index=len(history[combo]) + 1)
        elapsed = round((time.perf_counter() - started - (_slept[0] - slept_before)) * 1000)
        history[combo].append(question)
        attempts = max([r.get("attempt") or 0 for r in records] or [1])
        if any(r.get("judge_exhausted") for r in records):
            outcome = "exhausted"
        elif any(r.get("used_fallback") for r in records):
            outcome = "gen-fallback"  # generator's own LLM-failure fallback, not judged
        elif any(r.get("error") for r in records):
            outcome = "fail-open"
        else:
            outcome = "passed" if enabled else "unjudged"
        rows.append((attempts, elapsed, outcome))
        print(f"  {index + 1:2d}. [{combo}] attempts={attempts} {elapsed:5d} ms {outcome:9s} {question}")
    return rows


def part_b():
    print(f"\n== B. real loop, 20 generations (judge {judge.QUESTION_JUDGE_MODEL}) ==")
    rows = generations(True)
    print("attempts distribution:", dict(sorted(collections.Counter(a for a, _ms, _o in rows).items())))
    print("outcomes:", dict(collections.Counter(o for _a, _ms, o in rows)))
    first = [ms for a, ms, _o in rows if a == 1]
    more = [ms for a, ms, _o in rows if a > 1]
    print(f"time per question: first-try pass p50={pct(first, 50)} ms max={max(first) if first else None} ms; "
          f"with regeneration p50={pct(more, 50)} ms max={max(more) if more else None} ms")
    return rows


def part_c():
    print("\n== C. same 20 generations with QUESTION_JUDGE_ENABLED=false ==")
    rows = generations(False)
    return rows


if __name__ == "__main__":
    if len(sys.argv) > 1:
        judge.QUESTION_JUDGE_MODEL = sys.argv[1]
    parts = sys.argv[2] if len(sys.argv) > 2 else "ABC"
    started = time.monotonic()
    if "A" in parts:
        part_a()
    on = part_b() if "B" in parts else None
    off = part_c() if "C" in parts else None
    if on and off:
        on_ms, off_ms = [ms for _a, ms, _o in on], [ms for _a, ms, _o in off]
        print(f"\nlatency per question: judge ON p50={pct(on_ms, 50)} mean={round(statistics.mean(on_ms))} ms | "
              f"judge OFF p50={pct(off_ms, 50)} mean={round(statistics.mean(off_ms))} ms | "
              f"added by judge: mean {round(statistics.mean(on_ms) - statistics.mean(off_ms))} ms")
    print(f"\nAPI requests used: {dict(_requests)} = {sum(_requests.values())} of the 1,000/day limit (per model); "
          f"run time {round(time.monotonic() - started)} s")
