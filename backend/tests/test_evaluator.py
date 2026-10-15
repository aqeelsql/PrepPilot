"""Failure-path tests for question_gen/evaluator.py, with the Groq client
mocked (no network). Run from backend/:  py -m unittest discover -s tests -v"""

import json
import unittest
from types import SimpleNamespace
from unittest import mock

import httpx
from groq import APITimeoutError, RateLimitError

from app.modules.question_gen import evaluator as ev

GOOD = {
    "relevance": 4, "correctness": 3, "completeness": 3, "clarity": 4, "off_topic": False, "non_answer": False,
    "strengths": ["a", "b", "c"], "gaps": ["g"], "key_points_missed": ["k1", "k2", "k3", "k4"],
    "feedback": "Do X.", "reason": "Addresses it.",
}
ANSWER = "I would use class weights and evaluate with precision and recall on a stratified split."


def response(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))], usage=None)


class EvaluatorFailureTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(ev, "log_llm_usage")
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_with(self, *side_effects):
        with mock.patch.object(ev._client.chat.completions, "create", side_effect=list(side_effects)) as create, mock.patch.object(ev.time, "sleep"):
            result = ev.evaluate_answer("Data Scientist", "Q?", ANSWER)
        return result, create.call_count

    def assert_failed_without_numbers(self, result):
        self.assertEqual(result["status"], "failed")
        for key in ev.RATING_KEYS:
            self.assertIsNone(result[key])
        self.assertIsNone(result["feedback"])

    def test_invalid_json_twice_fails_after_one_retry(self):
        result, calls = self.run_with(response("not json"), response("{\"relevance\": 9}"))
        self.assertEqual(calls, 2)
        self.assert_failed_without_numbers(result)

    def test_timeout_twice_fails_after_one_retry(self):
        timeout = APITimeoutError(request=httpx.Request("POST", "https://api.groq.com"))
        result, calls = self.run_with(timeout, timeout)
        self.assertEqual(calls, 2)
        self.assert_failed_without_numbers(result)

    def test_retry_recovers(self):
        result, calls = self.run_with(response("oops"), response(json.dumps(GOOD)))
        self.assertEqual(calls, 2)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(result["strengths"]), 2)  # trimmed to limit
        self.assertEqual(len(result["key_points_missed"]), 3)

    def test_rate_limit_waits_before_retry(self):
        limited = RateLimitError(
            "rate limited",
            response=httpx.Response(429, headers={"retry-after": "3"}, request=httpx.Request("POST", "https://api.groq.com")),
            body=None,
        )
        with mock.patch.object(ev._client.chat.completions, "create", side_effect=[limited, response(json.dumps(GOOD))]), mock.patch.object(ev.time, "sleep") as sleep:
            result = ev.evaluate_answer("Data Scientist", "Q?", ANSWER)
        sleep.assert_called_once_with(3.0)
        self.assertEqual(result["status"], "ok")

    def test_short_answer_skips_the_call(self):
        with mock.patch.object(ev._client.chat.completions, "create") as create:
            result = ev.evaluate_answer("Data Scientist", "Q?", "I don't know.")
        create.assert_not_called()
        self.assertEqual(result["status"], "skipped")
        self.assertTrue(result["non_answer"])

    def test_off_topic_is_never_non_answer(self):
        both = dict(GOOD, relevance=1, off_topic=True, non_answer=True)
        result, _ = self.run_with(response(json.dumps(both)))
        self.assertTrue(result["off_topic"])
        self.assertFalse(result["non_answer"])

    def test_bool_is_not_a_rating(self):
        result, calls = self.run_with(response(json.dumps(dict(GOOD, clarity=True))), response(json.dumps(dict(GOOD, clarity=True))))
        self.assertEqual(calls, 2)
        self.assert_failed_without_numbers(result)


if __name__ == "__main__":
    unittest.main()
