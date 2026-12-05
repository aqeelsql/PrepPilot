"""Question judge (question_gen/judge.py) with Groq and the generator
mocked — no network. Run from backend/:  py -m unittest discover -s tests -t ."""

import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import httpx
from groq import APIConnectionError, APITimeoutError, RateLimitError

from app.modules.question_gen import adaptive, judge
from app.modules.question_gen import service as generator

ROLE = "Backend Developer"
JD = "Requirements: Python, PostgreSQL, Kafka event streaming, REST API design, Kubernetes deployment."
RESUME = "Built a payment reconciliation service in Django and PostgreSQL. Final-year project: traffic sign recognition with CNNs. Hobbies: chess."


def verdict(role=True, jd=None, resume=None, generic=False, single=True, evidence="", reason="ok", difficulty_match=True, difficulty_reason="ok"):
    return {"matches_role": role, "matches_jd": jd, "matches_resume": resume, "generic": generic,
            "single_question": single, "evidence": evidence, "reason": reason,
            "difficulty_match": difficulty_match, "difficulty_reason": difficulty_reason}


def response(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))], usage=None)


def judge_once(payload, jd=JD, resume=RESUME, question="Q?", requested_band=None):
    content = payload if isinstance(payload, str) else json.dumps(payload)
    with mock.patch.object(judge._client.chat.completions, "create", return_value=response(content)) as create:
        result = judge.judge_question(ROLE, jd, resume, question, requested_band=requested_band)
    return result, create


class Base(unittest.TestCase):
    def setUp(self):
        self.records = []
        for target, name in ((judge.repository, "log_question_judgement"), (judge.repository, "log_llm_usage")):
            patcher = mock.patch.object(target, name, side_effect=self.records.append if name == "log_question_judgement" else None)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {"QUESTION_JUDGE_ENABLED": "true"})
        env.start()
        self.addCleanup(env.stop)


class PassRuleTests(Base):
    def test_resume_only_is_enough(self):
        result, _ = judge_once(verdict(role=False, jd=False, resume=True, evidence="payment reconciliation service in Django"))
        self.assertTrue(result["passed"])
        self.assertTrue(result["evidence_verified"])

    def test_jd_only_is_enough(self):
        result, _ = judge_once(verdict(role=False, jd=True, resume=False, evidence="Kafka event streaming"))
        self.assertTrue(result["passed"])

    def test_role_only_is_enough_and_weak_without_sources(self):
        result, _ = judge_once(verdict(role=True, jd=None, resume=None), jd="", resume="")
        self.assertTrue(result["passed"])
        self.assertTrue(result["weak_reference"])

    def test_unprovided_source_is_null_and_provided_null_is_false(self):
        result, _ = judge_once(verdict(role=True, jd=True, resume=None, evidence="Kafka event streaming"), jd="", resume=RESUME)
        self.assertIsNone(result["matches_jd"])  # not provided: null whatever the model says
        self.assertFalse(result["matches_resume"])  # provided but null: false

    def test_hobby_from_resume_rejected(self):
        result, _ = judge_once(verdict(role=False, jd=False, resume=False, reason="hobby"))
        self.assertFalse(result["passed"])

    def test_generic_rejected(self):
        result, _ = judge_once(verdict(role=True, jd=False, resume=False, generic=True))
        self.assertFalse(result["passed"])

    def test_multi_part_rejected(self):
        result, _ = judge_once(verdict(role=True, single=False))
        self.assertFalse(result["passed"])

    def test_evidence_check_flips_fabricated_source(self):
        result, _ = judge_once(verdict(role=False, jd=True, resume=False, evidence="ten years of Rust embedded firmware experience"))
        self.assertFalse(result["matches_jd"])
        self.assertFalse(result["evidence_verified"])
        self.assertFalse(result["passed"])


class FailOpenTests(Base):
    def fail_with(self, error):
        with mock.patch.object(judge._client.chat.completions, "create", side_effect=error) as create:
            result = judge.judge_question(ROLE, JD, RESUME, "Q?")
        self.assertEqual(create.call_count, 1)  # never retried
        self.assertIsNone(result["passed"])
        return result

    def test_timeout(self):
        self.assertEqual(self.fail_with(APITimeoutError(request=httpx.Request("POST", "https://x"))) ["error"], "timeout")

    def test_rate_limited(self):
        error = RateLimitError("429", response=httpx.Response(429, request=httpx.Request("POST", "https://x")), body=None)
        self.assertEqual(self.fail_with(error)["error"], "rate_limited")

    def test_api_error(self):
        self.assertIn("APIConnectionError", self.fail_with(APIConnectionError(request=httpx.Request("POST", "https://x")))["error"])

    def test_invalid_json(self):
        result, create = judge_once("not json")
        self.assertEqual(create.call_count, 1)
        self.assertIsNone(result["passed"])
        self.assertTrue(result["error"].startswith("invalid_response"))

    def test_loop_accepts_on_judge_error(self):
        with mock.patch.object(generator, "generate_question_result", return_value=("Q one?", False)) as gen, \
             mock.patch.object(judge, "judge_question", return_value={"passed": None, "error": "timeout", "judge_ms": 3000, "reason": None}):
            self.assertEqual(judge.generate_checked_question(ROLE, JD, []), "Q one?")
        self.assertEqual(gen.call_count, 1)


class LoopTests(Base):
    def run_loop(self, generated, verdicts, previous=()):
        verdict_iter = iter(verdicts)
        judged = []

        def fake_judge(role, jd, resume, question, requested_band=None):
            judged.append(question)
            passed = next(verdict_iter)
            return {"passed": passed, "error": None, "judge_ms": 5, "reason": None if passed else "off topic"}

        with mock.patch.object(generator, "generate_question_result", side_effect=[(q, False) for q in generated]) as gen, \
             mock.patch.object(judge, "judge_question", side_effect=fake_judge):
            question = judge.generate_checked_question(ROLE, JD, list(previous), RESUME, "", session_id="s1", question_index=len(previous) + 1)
        return question, gen, judged

    def test_rejection_regenerates_with_rejected_list(self):
        question, gen, _ = self.run_loop(["Bad one?", "Good one?"], [False, True])
        self.assertEqual(question, "Good one?")
        self.assertEqual(gen.call_args_list[1].kwargs["avoid"], [("Bad one?", "off topic")])

    def test_continues_over_several_rejections(self):
        question, gen, _ = self.run_loop(["A?", "B?", "C?", "D?"], [False, False, False, True])
        self.assertEqual(question, "D?")
        self.assertEqual(gen.call_count, 4)
        self.assertEqual(len(gen.call_args_list[3].kwargs["avoid"]), judge.AVOID_LAST_N)

    def test_duplicate_skips_judge_but_counts(self):
        question, gen, judged = self.run_loop(["Bad one?", "bad ONE!", "Good?"], [False, True])
        self.assertEqual(question, "Good?")
        self.assertEqual(judged, ["Bad one?", "Good?"])
        self.assertTrue(any(r.get("duplicate_skipped") for r in self.records))

    def test_exhausted_uses_silent_unrepeated_fallback_then_next_is_fresh(self):
        previous = ["Q1?", generator.fallback_question(ROLE, ["Q1?"])]  # position 2's fallback already asked
        question, gen, judged = self.run_loop([f"Bad {i}?" for i in range(judge.MAX_ATTEMPTS)], [False] * judge.MAX_ATTEMPTS, previous)
        self.assertEqual(gen.call_count, judge.MAX_ATTEMPTS)
        self.assertNotIn(question, previous)
        self.assertIn(question, [generator.fallback_question(ROLE, [""] * k) for k in range(8)])
        exhausted = [r for r in self.records if r.get("judge_exhausted")]
        self.assertEqual(len(exhausted), 1)
        self.assertTrue(exhausted[0]["used_fallback"])
        self.assertEqual(exhausted[0]["reason"], "max_attempts")
        # The next question runs a fresh loop: normal generation + judging.
        self.records.clear()
        question, gen, judged = self.run_loop(["Fresh?"], [True], previous + [question])
        self.assertEqual((question, gen.call_count, judged), ("Fresh?", 1, ["Fresh?"]))
        self.assertFalse(any(r.get("judge_exhausted") for r in self.records))

    def test_time_budget_exhausts_silently(self):
        with mock.patch.object(judge, "QUESTION_LOOP_BUDGET_S", -1):
            question, gen, judged = self.run_loop([], [])
        self.assertEqual(gen.call_count, 0)
        self.assertEqual(question, generator.fallback_question(ROLE, []))
        self.assertEqual(self.records[-1]["reason"], "time_budget")

    def test_generator_fallback_is_not_judged(self):
        with mock.patch.object(generator, "generate_question_result", return_value=("Fixed fallback?", True)), \
             mock.patch.object(judge, "judge_question") as judge_call:
            self.assertEqual(judge.generate_checked_question(ROLE, JD, []), "Fixed fallback?")
        judge_call.assert_not_called()

    def test_kill_switch_skips_judge(self):
        with mock.patch.dict(os.environ, {"QUESTION_JUDGE_ENABLED": "false"}), \
             mock.patch.object(generator, "generate_question_result", return_value=("Q?", False)), \
             mock.patch.object(judge, "judge_question") as judge_call:
            self.assertEqual(judge.generate_checked_question(ROLE, JD, []), "Q?")
        judge_call.assert_not_called()


class FallbackTests(unittest.TestCase):
    def test_fallback_never_repeats_in_session(self):
        asked = []
        for _ in range(8):
            asked.append(generator.fallback_question(ROLE, asked))
        self.assertEqual(len(set(asked)), 8)


# ---- difficulty check: output parsing ---------------------------------------


class DifficultyCheckParsingTests(Base):
    def test_low_and_high_are_checked_mid_is_not(self):
        result, create = judge_once(verdict(difficulty_match=True), requested_band=adaptive.LOW)
        self.assertTrue(result["band_checked"])
        self.assertIn("LOW", create.call_args.kwargs["messages"][1]["content"])

        result, create = judge_once(verdict(difficulty_match=False), requested_band=adaptive.HIGH)
        self.assertTrue(result["band_checked"])
        self.assertIn("HIGH", create.call_args.kwargs["messages"][1]["content"])

        result, create = judge_once(verdict(), requested_band=adaptive.MID)
        self.assertFalse(result["band_checked"])
        self.assertIn("NOT_CHECKED", create.call_args.kwargs["messages"][1]["content"])

        result, _ = judge_once(verdict(), requested_band=None)
        self.assertFalse(result["band_checked"])

    def test_valid_difficulty_match_parsed(self):
        result, _ = judge_once(verdict(difficulty_match=True, difficulty_reason="fits"), requested_band=adaptive.HIGH)
        self.assertTrue(result["difficulty_match"])
        self.assertEqual(result["difficulty_reason"], "fits")

    def test_missing_difficulty_match_is_none_not_a_parse_error(self):
        payload = verdict(difficulty_match=True)
        del payload["difficulty_match"]
        del payload["difficulty_reason"]
        result, _ = judge_once(payload, requested_band=adaptive.HIGH)
        self.assertTrue(result["passed"])  # relevance verdict still valid
        self.assertIsNone(result["difficulty_match"])
        self.assertIsNone(result["difficulty_reason"])

    def test_invalid_type_difficulty_match_is_none(self):
        payload = verdict()
        payload["difficulty_match"] = "yes"  # not a bool
        result, _ = judge_once(payload, requested_band=adaptive.HIGH)
        self.assertTrue(result["passed"])
        self.assertIsNone(result["difficulty_match"])

    def test_whole_judge_call_failure_still_fails_open(self):
        with mock.patch.object(judge._client.chat.completions, "create", side_effect=APITimeoutError(request=httpx.Request("POST", "https://x"))):
            result = judge.judge_question(ROLE, JD, RESUME, "Q?", requested_band=adaptive.HIGH)
        self.assertIsNone(result["passed"])
        self.assertEqual(result["error"], "timeout")
        self.assertIsNone(result.get("difficulty_match"))


# ---- difficulty check: retry / mismatch_accepted / fallback interaction ----


class DifficultyRetryTests(Base):
    def run_loop_with_difficulty(self, generated, judge_results, previous=(), requested_band=adaptive.HIGH):
        """judge_results: list of (passed, difficulty_match, reason) per attempt."""
        results_iter = iter(judge_results)

        def fake_judge(role, jd, resume, question, requested_band=None):
            passed, difficulty_match, reason = next(results_iter)
            return {
                "passed": passed, "error": None, "judge_ms": 5, "reason": reason if not passed else None,
                "difficulty_match": difficulty_match, "difficulty_reason": reason,
            }

        trace_out = {}
        with mock.patch.object(generator, "generate_question_result", side_effect=[(q, False) for q in generated]) as gen, \
             mock.patch.object(judge, "judge_question", side_effect=fake_judge):
            question = judge.generate_checked_question(
                ROLE, JD, list(previous), RESUME, "", session_id="s1", question_index=len(previous) + 1,
                requested_band=requested_band, trace_out=trace_out,
            )
        return question, gen, trace_out["difficulty_check"]

    def test_mismatch_then_second_attempt_passes_is_passed_after_retry(self):
        question, gen, check = self.run_loop_with_difficulty(
            ["Too easy?", "Scenario one?"],
            [(True, False, "too simple"), (True, True, "fits")],
        )
        self.assertEqual(question, "Scenario one?")
        self.assertEqual(gen.call_count, 2)
        self.assertEqual(check["status"], "passed_after_retry")
        self.assertEqual(check["retries"], 1)
        self.assertEqual(len(check["attempts"]), 2)
        self.assertFalse(check["attempts"][0]["difficulty_match"])
        self.assertTrue(check["attempts"][1]["difficulty_match"])
        # Retries reuse the existing avoid-list mechanism (same attempt budget).
        self.assertIn("difficulty mismatch", gen.call_args_list[1].kwargs["avoid"][0][1])

    def test_retries_exhausted_accepts_relevant_question_not_fixed_fallback(self):
        with mock.patch.object(adaptive, "max_difficulty_retries", return_value=1):
            question, gen, check = self.run_loop_with_difficulty(
                ["Attempt one?", "Attempt two?"],
                [(True, False, "too simple"), (True, False, "still too simple")],
            )
        self.assertEqual(question, "Attempt two?")  # the last relevant (but mismatched) question, never the fixed fallback
        self.assertNotIn(question, [generator.fallback_question(ROLE, [""] * k) for k in range(8)])
        self.assertEqual(gen.call_count, 2)
        self.assertEqual(check["status"], "mismatch_accepted")

    def test_relevance_failure_is_unaffected_by_difficulty_check(self):
        # A pure relevance rejection still regenerates and is judged again,
        # exactly as before difficulty checking existed.
        question, gen, check = self.run_loop_with_difficulty(
            ["Off topic?", "On topic, right band?"],
            [(False, None, "off topic"), (True, True, "fits")],
        )
        self.assertEqual(question, "On topic, right band?")
        self.assertEqual(check["status"], "passed")
        self.assertEqual(check["retries"], 0)

    def test_mid_band_is_not_checked_and_never_retries(self):
        question, gen, check = self.run_loop_with_difficulty(
            ["Any question?"], [(True, True, "n/a")], requested_band=adaptive.MID,
        )
        self.assertEqual(question, "Any question?")
        self.assertEqual(gen.call_count, 1)
        self.assertEqual(check["status"], "not_checked")

    def test_difficulty_retries_count_inside_the_existing_attempt_limit(self):
        with mock.patch.object(adaptive, "max_difficulty_retries", return_value=judge.MAX_ATTEMPTS + 5):
            question, gen, check = self.run_loop_with_difficulty(
                [f"Attempt {i}?" for i in range(judge.MAX_ATTEMPTS)],
                [(True, False, "too simple")] * judge.MAX_ATTEMPTS,
            )
        self.assertEqual(gen.call_count, judge.MAX_ATTEMPTS)  # never exceeds the generator's own attempt budget
        self.assertEqual(check["status"], "mismatch_accepted")

    def test_time_budget_exhausted_with_a_pending_mismatch_is_accepted_not_fallback(self):
        results_iter = iter([(True, False, "too simple")])

        def fake_judge(role, jd, resume, question, requested_band=None):
            passed, difficulty_match, reason = next(results_iter)
            return {"passed": passed, "error": None, "judge_ms": 5, "reason": None, "difficulty_match": difficulty_match, "difficulty_reason": reason}

        with mock.patch.object(generator, "generate_question_result", side_effect=[("First?", False), ("Second?", False)]), \
             mock.patch.object(judge, "judge_question", side_effect=fake_judge), \
             mock.patch.object(judge, "QUESTION_LOOP_BUDGET_S", 10):
            # Make the deadline pass right after the first (mismatched) attempt.
            real_monotonic = judge.time.monotonic
            calls = {"n": 0}

            def fake_monotonic():
                calls["n"] += 1
                return real_monotonic() if calls["n"] <= 3 else real_monotonic() + 1000

            with mock.patch.object(judge.time, "monotonic", side_effect=fake_monotonic):
                trace_out = {}
                question = judge.generate_checked_question(
                    ROLE, JD, [], RESUME, "", session_id="s1", question_index=1,
                    requested_band=adaptive.HIGH, trace_out=trace_out,
                )
        self.assertEqual(question, "First?")
        self.assertEqual(trace_out["difficulty_check"]["status"], "mismatch_accepted")


if __name__ == "__main__":
    unittest.main()
