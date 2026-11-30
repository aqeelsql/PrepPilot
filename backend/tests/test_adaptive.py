"""Adaptive difficulty: the pure band/instruction helpers (question_gen/adaptive.py),
the pending-evaluation poll and the per-question plan (interview/service.py), and
prompt integration (question_gen/service.py). No network, no real DB.
Run from backend/:  py -m unittest discover -s tests -t ."""

import os
import unittest
from types import SimpleNamespace
from unittest import mock

from app.modules.interview import service as interview_service
from app.modules.interview.repository import AnswerRepository
from app.modules.question_gen import adaptive
from app.modules.question_gen import service as generator


# ---- performance_band -------------------------------------------------------


class PerformanceBandTests(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(adaptive.performance_band([49.9]), adaptive.LOW)
        self.assertEqual(adaptive.performance_band([50]), adaptive.MID)
        self.assertEqual(adaptive.performance_band([74.9]), adaptive.MID)
        self.assertEqual(adaptive.performance_band([75]), adaptive.HIGH)

    def test_window_of_one_uses_only_the_latest(self):
        self.assertEqual(adaptive.performance_band([90, 10], window=1), adaptive.LOW)

    def test_window_of_two_averages_last_two(self):
        # (90 + 10) / 2 = 50 -> MID
        self.assertEqual(adaptive.performance_band([0, 90, 10], window=2), adaptive.MID)

    def test_empty_list_is_none(self):
        self.assertIsNone(adaptive.performance_band([]))

    def test_none_entries_are_dropped_before_averaging(self):
        self.assertEqual(adaptive.performance_band([None, None, 80], window=2), adaptive.HIGH)

    def test_all_none_is_none(self):
        self.assertIsNone(adaptive.performance_band([None, None]))

    def test_scores_longer_than_window_only_uses_the_tail(self):
        self.assertEqual(adaptive.performance_band([0, 0, 0, 90], window=1), adaptive.HIGH)

    def test_custom_thresholds(self):
        self.assertEqual(adaptive.performance_band([60], low=70, high=90), adaptive.LOW)
        self.assertEqual(adaptive.performance_band([90], low=70, high=90), adaptive.HIGH)


# ---- build_adaptive_context -------------------------------------------------


class AdaptiveContextTests(unittest.TestCase):
    def test_each_band_has_its_own_instruction(self):
        low = adaptive.build_adaptive_context(adaptive.LOW)
        mid = adaptive.build_adaptive_context(adaptive.MID)
        high = adaptive.build_adaptive_context(adaptive.HIGH)
        self.assertIn("struggling", low)
        self.assertIn("doing fine", mid)
        self.assertIn("strong", high)
        self.assertNotEqual(low, mid)
        self.assertNotEqual(mid, high)

    def test_previous_question_and_answer_only_appear_when_given(self):
        bare = adaptive.build_adaptive_context(adaptive.MID)
        self.assertNotIn("Previous question", bare)
        self.assertNotIn("last answer", bare)

        with_question = adaptive.build_adaptive_context(adaptive.MID, last_question="What is a hash table?")
        self.assertIn("What is a hash table?", with_question)
        self.assertNotIn("last answer", with_question)

        with_both = adaptive.build_adaptive_context(adaptive.MID, last_question="Q?", last_answer_summary="It is a dictionary.")
        self.assertIn("Q?", with_both)
        self.assertIn("It is a dictionary.", with_both)

    def test_long_transcript_is_truncated(self):
        long_answer = "word " * 200  # far over MAX_ANSWER_SUMMARY_CHARS
        context = adaptive.build_adaptive_context(adaptive.MID, last_answer_summary=long_answer)
        # The summary line itself must respect the cap (plus the "..." and the label).
        summary_line = next(line for line in context.splitlines() if line.startswith("Candidate's last answer"))
        self.assertLessEqual(len(summary_line) - len("Candidate's last answer (summary): "), adaptive.MAX_ANSWER_SUMMARY_CHARS + 3)
        self.assertTrue(summary_line.endswith("..."))


# ---- start difficulty mapping -----------------------------------------------


class StartDifficultyTests(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(adaptive.start_difficulty_band("easy"), adaptive.LOW)
        self.assertEqual(adaptive.start_difficulty_band("medium"), adaptive.MID)
        self.assertEqual(adaptive.start_difficulty_band("hard"), adaptive.HIGH)

    def test_missing_or_unknown_defaults_to_mid(self):
        self.assertEqual(adaptive.start_difficulty_band(None), adaptive.MID)
        self.assertEqual(adaptive.start_difficulty_band(""), adaptive.MID)
        self.assertEqual(adaptive.start_difficulty_band("expert"), adaptive.MID)


# ---- config readers (invalid env values fall back to defaults) -------------


class ConfigTests(unittest.TestCase):
    def test_mode_defaults_and_rejects_unknown(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ADAPTIVE_MODE", None)
            self.assertEqual(adaptive.mode(), adaptive.MODE_OFF)
        with mock.patch.dict(os.environ, {"ADAPTIVE_MODE": "bogus"}):
            self.assertEqual(adaptive.mode(), adaptive.MODE_OFF)
        with mock.patch.dict(os.environ, {"ADAPTIVE_MODE": "ON"}):
            self.assertEqual(adaptive.mode(), adaptive.MODE_ON)

    def test_invalid_numeric_env_falls_back_to_default(self):
        with mock.patch.dict(os.environ, {"ADAPTIVE_LOW": "not-a-number"}):
            self.assertEqual(adaptive.low_threshold(), 50)
        with mock.patch.dict(os.environ, {"ADAPTIVE_WINDOW": "0"}):
            self.assertEqual(adaptive.window_size(), 2)


# ---- pending-evaluation poll (interview/service.py) -------------------------


class PollPendingScoreTests(unittest.TestCase):
    def test_score_ready_immediately(self):
        with mock.patch.object(AnswerRepository, "find_by_id", return_value={"evaluation": {"status": "ok"}, "score": 82}):
            result = interview_service._poll_pending_score("aid", wait_s=2.0)
        self.assertEqual(result, 82)

    def test_score_appears_on_second_poll(self):
        pending = {"evaluation": {"status": "pending"}}
        ok = {"evaluation": {"status": "ok"}, "score": 64}
        with mock.patch.object(AnswerRepository, "find_by_id", side_effect=[pending, ok]), \
             mock.patch.object(interview_service.time, "sleep"), \
             mock.patch.object(interview_service.time, "monotonic", side_effect=[0.0, 0.1, 0.1]):
            result = interview_service._poll_pending_score("aid", wait_s=2.0)
        self.assertEqual(result, 64)

    def test_never_resolves_returns_after_the_wait(self):
        pending = {"evaluation": {"status": "pending"}}
        with mock.patch.object(AnswerRepository, "find_by_id", return_value=pending), \
             mock.patch.object(interview_service.time, "sleep"), \
             mock.patch.object(interview_service.time, "monotonic", side_effect=[0.0, 0.2, 0.4, 2.1]):
            result = interview_service._poll_pending_score("aid", wait_s=2.0)
        self.assertIsNone(result)

    def test_repository_exception_is_swallowed(self):
        with mock.patch.object(AnswerRepository, "find_by_id", side_effect=RuntimeError("db down")):
            result = interview_service._poll_pending_score("aid", wait_s=2.0)
        self.assertIsNone(result)


# ---- _adaptive_plan: mode off / shadow / on, edge cases ---------------------


def answer(score, status, answer_text="An answer.", answer_id="a1"):
    return {"_id": answer_id, "score": score, "answerText": answer_text, "evaluation": {"status": status}}


class AdaptivePlanTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for key in ("ADAPTIVE_MODE", "ADAPTIVE_LOW", "ADAPTIVE_HIGH", "ADAPTIVE_WINDOW", "ADAPTIVE_WAIT_SECONDS"):
            os.environ.pop(key, None)

    def test_mode_off_returns_nothing_and_never_touches_the_db(self):
        with mock.patch.object(interview_service, "_answers_in_order") as answers_mock:
            result = interview_service._adaptive_plan({"_id": "s1"}, [])
        self.assertEqual(result, (None, None, None))
        answers_mock.assert_not_called()

    def test_first_question_uses_start_difficulty(self):
        os.environ["ADAPTIVE_MODE"] = "on"
        with mock.patch.object(interview_service, "_answers_in_order", return_value=[]):
            context, band, shadow_band = interview_service._adaptive_plan({"_id": "s1", "startDifficulty": "hard"}, [])
        self.assertEqual(band, adaptive.HIGH)
        self.assertIsNone(shadow_band)
        self.assertIn("strong", context)

    def test_excludes_skipped_failed_and_pending(self):
        os.environ["ADAPTIVE_MODE"] = "on"
        answers = [answer(90, "ok"), answer(None, "skipped"), answer(None, "failed")]
        with mock.patch.object(interview_service, "_answers_in_order", return_value=answers):
            _context, band, _shadow = interview_service._adaptive_plan({"_id": "s1"}, ["Q1", "Q2", "Q3"])
        # Only the one "ok" score (90) counts -> HIGH, regardless of the skipped/failed rows after it.
        self.assertEqual(band, adaptive.HIGH)

    def test_on_mode_builds_context_and_stores_band_only(self):
        os.environ["ADAPTIVE_MODE"] = "on"
        answers = [answer(30, "ok")]
        with mock.patch.object(interview_service, "_answers_in_order", return_value=answers):
            context, band, shadow_band = interview_service._adaptive_plan({"_id": "s1"}, ["Q1"])
        self.assertEqual(band, adaptive.LOW)
        self.assertIsNone(shadow_band)
        self.assertIn("struggling", context)
        self.assertIn("Q1", context)

    def test_shadow_mode_computes_band_but_returns_no_prompt_context(self):
        os.environ["ADAPTIVE_MODE"] = "shadow"
        answers = [answer(90, "ok")]
        with mock.patch.object(interview_service, "_answers_in_order", return_value=answers):
            context, band, shadow_band = interview_service._adaptive_plan({"_id": "s1"}, ["Q1"])
        self.assertIsNone(context)
        self.assertIsNone(band)
        self.assertEqual(shadow_band, adaptive.HIGH)

    def test_pending_latest_answer_waits_then_counts_if_resolved(self):
        os.environ["ADAPTIVE_MODE"] = "on"
        answers = [answer(80, "ok"), answer(None, "pending", answer_id="a2")]
        with mock.patch.object(interview_service, "_answers_in_order", return_value=answers), \
             mock.patch.object(interview_service, "_poll_pending_score", return_value=20) as poll_mock:
            _context, band, _shadow = interview_service._adaptive_plan({"_id": "s1"}, ["Q1", "Q2"])
        poll_mock.assert_called_once()
        # window defaults to 2: (80 + 20) / 2 = 50 -> MID
        self.assertEqual(band, adaptive.MID)

    def test_pending_latest_answer_excluded_if_never_resolved(self):
        os.environ["ADAPTIVE_MODE"] = "on"
        answers = [answer(80, "ok"), answer(None, "pending", answer_id="a2")]
        with mock.patch.object(interview_service, "_answers_in_order", return_value=answers), \
             mock.patch.object(interview_service, "_poll_pending_score", return_value=None):
            _context, band, _shadow = interview_service._adaptive_plan({"_id": "s1"}, ["Q1", "Q2"])
        # Only the 80 counts -> HIGH.
        self.assertEqual(band, adaptive.HIGH)

    def test_exception_falls_back_to_unmodified_prompt(self):
        os.environ["ADAPTIVE_MODE"] = "on"
        with mock.patch.object(interview_service, "_answers_in_order", side_effect=RuntimeError("db down")):
            result = interview_service._adaptive_plan({"_id": "s1"}, [])
        self.assertEqual(result, (None, None, None))


# ---- prompt integration (question_gen/service.py) ---------------------------


def groq_response(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))], usage=None)


class PromptIntegrationTests(unittest.TestCase):
    def _generate(self, adaptive_context):
        with mock.patch.object(generator.client.chat.completions, "create", return_value=groq_response("A generated question?")) as create:
            generator.generate_question_result("Backend Developer", "", [], adaptive_context=adaptive_context)
        return create.call_args.kwargs["messages"][1]["content"]

    def test_no_adaptive_context_is_the_unmodified_prompt(self):
        prompt = self._generate(None)
        self.assertNotIn("struggling", prompt)
        self.assertNotIn("doing fine", prompt)
        self.assertNotIn("strong", prompt)
        self.assertTrue(prompt.rstrip().endswith("No preamble, no numbering."))

    def test_adaptive_context_is_appended_verbatim(self):
        context = adaptive.build_adaptive_context(adaptive.HIGH)
        prompt = self._generate(context)
        self.assertTrue(prompt.rstrip().endswith(context))
        self.assertIn("strong", prompt)


if __name__ == "__main__":
    unittest.main()
