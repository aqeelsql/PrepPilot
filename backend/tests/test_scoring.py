"""Unit tests for shared/scoring.py and voice/batch_analyzer transcript metrics.
Run from backend/:  py -m unittest discover -s tests -v"""

import unittest

from app.shared import scoring
from app.shared import scoring_constants as K
from app.shared.scoring import AnswerInputs, combine, lin_down, lin_up, score_answer, session_feedback, summarize_session, trap


def ok_eval(relevance=4, correctness=4, completeness=4, clarity=4, off_topic=False, non_answer=False):
    return {
        "relevance": relevance, "correctness": correctness, "completeness": completeness, "clarity": clarity,
        "off_topic": off_topic, "non_answer": non_answer, "strengths": ["s"], "gaps": ["g"],
        "key_points_missed": ["k"], "feedback": "f", "reason": "r", "model": "m", "status": "ok",
    }


def speech(**overrides):
    """A fluent, well-paced answer with audio; camera off unless overridden."""
    base = dict(
        word_count=120, wpm=135, filler_rate=0.5, pause_rate=0.0, hedge_rate=0.5, latency_s=2.0,
        pitch_st=2.5, energy_cv=0.35, voiced_s=40.0, loudness_dbfs=-28.0, evaluation=ok_eval(5, 5, 5, 5),
    )
    base.update(overrides)
    return AnswerInputs(**base)


class CurveTests(unittest.TestCase):
    def test_lin_up(self):
        self.assertEqual(lin_up(0, 1, 3), 0)
        self.assertEqual(lin_up(1, 1, 3), 0)
        self.assertEqual(lin_up(2, 1, 3), 50)
        self.assertEqual(lin_up(3, 1, 3), 100)
        self.assertEqual(lin_up(9, 1, 3), 100)

    def test_lin_down(self):
        self.assertEqual(lin_down(0, 1, 10), 100)
        self.assertEqual(lin_down(1, 1, 10), 100)
        self.assertAlmostEqual(lin_down(5.5, 1, 10), 50)
        self.assertEqual(lin_down(10, 1, 10), 0)
        self.assertEqual(lin_down(50, 1, 10), 0)

    def test_trap(self):
        self.assertEqual(trap(70, 70, 110, 160, 200), 0)
        self.assertEqual(trap(90, 70, 110, 160, 200), 50)
        self.assertEqual(trap(110, 70, 110, 160, 200), 100)
        self.assertEqual(trap(160, 70, 110, 160, 200), 100)
        self.assertEqual(trap(180, 70, 110, 160, 200), 50)
        self.assertEqual(trap(250, 70, 110, 160, 200), 0)

    def test_weights_sum_to_one(self):
        for weights in (K.CONTENT_WEIGHTS, K.COMMUNICATION_WEIGHTS, K.CONFIDENCE_WEIGHTS, K.OVERALL_WEIGHTS):
            self.assertAlmostEqual(sum(weights.values()), 1.0, places=9)
        self.assertAlmostEqual(K.VOCAL_PITCH_WEIGHT + K.VOCAL_ENERGY_WEIGHT, 1.0, places=9)


class MissingDataTests(unittest.TestCase):
    def test_renormalisation(self):
        score, coverage = combine({"a": 100, "b": None, "c": 50}, {"a": 0.5, "b": 0.25, "c": 0.25})
        self.assertEqual(coverage, 0.75)
        self.assertAlmostEqual(score, (100 * 0.5 + 50 * 0.25) / 0.75)

    def test_camera_off_confidence_coverage_is_055(self):
        scores = score_answer(speech())
        self.assertEqual(scores["coverage"]["confidence"], 0.55)
        self.assertIsNotNone(scores["confidence"])
        self.assertIn("vision_missing", scores["flags"])

    def test_camera_off_without_latency_is_null(self):
        scores = score_answer(speech(latency_s=None))
        self.assertEqual(scores["coverage"]["confidence"], 0.45)
        self.assertIsNone(scores["confidence"])

    def test_no_inputs_is_null(self):
        scores = score_answer(AnswerInputs())
        for key in ("content", "confidence"):
            self.assertIsNone(scores[key], key)
        self.assertIn("audio_missing", scores["flags"])

    def test_no_audio_nulls_only_audio_components(self):
        scores = score_answer(speech(pitch_st=None, energy_cv=None, voiced_s=None, loudness_dbfs=None))
        self.assertIsNone(scores["components"]["s_vocal"]["score"])
        self.assertIsNone(scores["components"]["s_loud"]["score"])
        self.assertIsNotNone(scores["components"]["s_fill"]["score"])
        self.assertIsNotNone(scores["communication"])
        self.assertIn("audio_missing", scores["flags"])

    def test_failed_evaluation_nulls_content_never_defaults(self):
        scores = score_answer(speech(evaluation={"status": "failed"}))
        self.assertIsNone(scores["content"])
        self.assertIn("evaluation_failed", scores["flags"])
        self.assertIsNotNone(scores["overall"])  # comm + conf = 0.55 coverage
        self.assertEqual(scores["coverage"]["overall"], 0.55)
        self.assertFalse(scores["contentEvaluated"])
        self.assertFalse(scores["overall_gated"])  # Content is None, never gated
        self.assertIsNone(scores["gate_reason"])

    def test_pending_is_provisional(self):
        scores = score_answer(speech(evaluation={"status": "pending"}))
        self.assertTrue(scores["provisional"])
        self.assertIsNone(scores["content"])
        self.assertIsNone(scores["components"]["s_clarity"]["score"])
        self.assertFalse(scores["contentEvaluated"])
        self.assertFalse(scores["overall_gated"])
        self.assertIsNotNone(scores["overall"])  # renormalised comm+conf, same as "failed"


class ContentTests(unittest.TestCase):
    def test_formula(self):
        scores = score_answer(speech(evaluation=ok_eval(5, 3, 1)))
        self.assertEqual(scores["content"], round(0.40 * 100 + 0.35 * 50 + 0.25 * 0))

    def test_off_topic_gate(self):
        scores = score_answer(speech(evaluation=ok_eval(4, 5, 5, off_topic=True)))
        self.assertLessEqual(scores["content"], K.OFF_TOPIC_CONTENT_CAP)
        self.assertEqual(scores["overall"], K.GATED_OVERALL_VALUE)
        self.assertTrue(scores["overall_gated"])
        self.assertEqual(scores["gate_reason"], "off_topic")
        scores = score_answer(speech(evaluation=ok_eval(1, 5, 5)))
        self.assertLessEqual(scores["content"], K.OFF_TOPIC_CONTENT_CAP)
        self.assertEqual(scores["overall"], K.GATED_OVERALL_VALUE)
        self.assertEqual(scores["gate_reason"], "off_topic")

    def test_off_topic_with_small_nonzero_content_still_gates_overall_to_zero(self):
        # relevance=2/correctness=3/completeness=3 gives a real, nonzero
        # Content (capped at OFF_TOPIC_CONTENT_CAP, not 0) — Overall must
        # still be fully gated, not just reduced.
        scores = score_answer(speech(evaluation=ok_eval(2, 3, 3, 4, off_topic=True)))
        self.assertGreater(scores["content"], 0)
        self.assertEqual(scores["overall"], K.GATED_OVERALL_VALUE)
        self.assertEqual(scores["gate_reason"], "off_topic")

    def test_content_zero_with_high_delivery_gates_overall(self):
        # Content 0 (all three ratings at the floor) with fluent, calm
        # delivery must not let Communication/Confidence carry Overall.
        scores = score_answer(speech(evaluation=ok_eval(1, 1, 1, 5)))
        self.assertEqual(scores["content"], 0)
        self.assertGreaterEqual(scores["communication"], 80)
        self.assertGreaterEqual(scores["confidence"], 80)
        self.assertEqual(scores["overall"], K.GATED_OVERALL_VALUE)
        self.assertTrue(scores["overall_gated"])

    def test_off_topic_gate_caps_overall_even_with_high_communication_and_confidence(self):
        # Fluent, calm delivery (the `speech()` fixture) must not let Overall
        # leak through a high Communication/Confidence blend when the
        # content itself is off-topic — only Overall is gated, not them.
        scores = score_answer(speech(evaluation=ok_eval(5, 5, 5, off_topic=True)))
        self.assertGreaterEqual(scores["communication"], 85)
        self.assertGreaterEqual(scores["confidence"], 85)
        self.assertEqual(scores["overall"], K.GATED_OVERALL_VALUE)

    def test_non_answer_is_zero(self):
        scores = score_answer(speech(evaluation=ok_eval(1, 1, 1, 1, non_answer=True)))
        self.assertEqual(scores["content"], 0)
        self.assertEqual(scores["communication"], 0)
        self.assertEqual(scores["overall"], 0)
        self.assertEqual(scores["gate_reason"], "non_answer")
        self.assertIn("non_answer", scores["flags"])

    def test_non_answer_gates_overall_even_with_high_confidence(self):
        # speech()'s delivery inputs alone (fillers/pauses/latency/hedges)
        # would otherwise score Confidence highly; non_answer must still
        # force Overall to the gated value.
        scores = score_answer(speech(non_answer=True, evaluation={"status": "skipped", "non_answer": True}))
        self.assertGreaterEqual(scores["confidence"], 80)
        self.assertEqual(scores["overall"], K.GATED_OVERALL_VALUE)
        self.assertTrue(scores["overall_gated"])
        self.assertEqual(scores["gate_reason"], "non_answer")

    def test_content_none_is_never_gated(self):
        for status in ("skipped", "failed", "pending"):
            with self.subTest(status=status):
                scores = score_answer(speech(evaluation={"status": status}))
                self.assertIsNone(scores["content"])
                self.assertFalse(scores["overall_gated"])
                self.assertIsNone(scores["gate_reason"])
                self.assertFalse(scores["contentEvaluated"])
                self.assertIsNotNone(scores["overall"])  # renormalised comm+conf

    def test_normal_answer_is_not_gated(self):
        scores = score_answer(speech())
        self.assertFalse(scores["overall_gated"])
        self.assertIsNone(scores["gate_reason"])
        self.assertGreater(scores["overall"], K.GATED_OVERALL_VALUE)

    def test_inputs_used_labels_camera_microphone_and_content(self):
        no_camera_no_mic = score_answer(AnswerInputs(word_count=50, non_answer=False, evaluation=ok_eval()))
        self.assertEqual(no_camera_no_mic["inputs_used"], {"camera": False, "microphone": False, "content_evaluated": True})
        with_both = score_answer(speech(eye_contact_ratio=0.9, blink_rate_sub=0.1, brow_tension_sub=0.1, posture_flags_per_min=0))
        self.assertEqual(with_both["inputs_used"], {"camera": True, "microphone": True, "content_evaluated": True})
        unevaluated = score_answer(speech(evaluation={"status": "failed"}))
        self.assertFalse(unevaluated["inputs_used"]["content_evaluated"])


class ScriptedAnswerTests(unittest.TestCase):
    """B-tests (a)-(f): scores must move in the expected direction."""

    def setUp(self):
        self.fluent = score_answer(speech())

    def test_a_fluent_scores_high(self):
        self.assertGreaterEqual(self.fluent["communication"], 85)
        self.assertGreaterEqual(self.fluent["confidence"], 85)
        self.assertGreaterEqual(self.fluent["content"], 95)

    def test_b_many_fillers_lowers_communication_and_confidence(self):
        fillers = score_answer(speech(filler_rate=9.0))
        self.assertLess(fillers["communication"], self.fluent["communication"])
        self.assertLess(fillers["confidence"], self.fluent["confidence"])

    def test_c_long_pauses_lower_both(self):
        pauses = score_answer(speech(pause_rate=3.0))
        self.assertLess(pauses["communication"], self.fluent["communication"])
        self.assertLess(pauses["confidence"], self.fluent["confidence"])

    def test_d_fast_pace_lowers_communication(self):
        fast = score_answer(speech(wpm=195))
        self.assertLess(fast["communication"], self.fluent["communication"])

    def test_e_i_dont_know_is_very_low(self):
        idk = score_answer(AnswerInputs(word_count=3, non_answer=True, latency_s=2.0, evaluation={"status": "skipped", "non_answer": True}))
        self.assertEqual(idk["content"], 0)
        self.assertEqual(idk["communication"], 0)
        self.assertEqual(idk["overall"], 0)
        self.assertFalse(idk["contentEvaluated"])

    def test_f_camera_off_is_valid_and_flagged(self):
        self.assertIsNotNone(self.fluent["confidence"])
        self.assertIn("vision_missing", self.fluent["flags"])
        with_camera = score_answer(speech(eye_contact_ratio=0.9, blink_rate_sub=0.1, brow_tension_sub=0.1, posture_flags_per_min=0))
        self.assertEqual(with_camera["coverage"]["confidence"], 1.0)
        self.assertNotIn("vision_missing", with_camera["flags"])

    def test_breakdown_explains_score(self):
        components = self.fluent["components"]
        total = sum(row["contribution"]["communication"] for row in components.values() if (row["contribution"] or {}).get("communication") is not None)
        self.assertAlmostEqual(total, self.fluent["communication"], delta=1)


def _fake_answer(content, communication, confidence, overall, overall_gated, provisional=False, status="ok"):
    """A minimal score_answer()-shaped dict for session-level tests that need
    exact, deterministic per-answer numbers rather than curve outputs."""
    evaluation = {"status": status}
    if status == "ok":
        evaluation.update(relevance=4, correctness=4, completeness=4, clarity=4)
    return {
        "content": content, "communication": communication, "confidence": confidence, "overall": overall,
        "overall_gated": overall_gated, "provisional": provisional, "evaluation": evaluation, "components": {},
    }


class SessionTests(unittest.TestCase):
    def test_mean_of_non_null_and_variation(self):
        answers = [score_answer(speech()), score_answer(speech(filler_rate=9.0, pause_rate=3.0)), score_answer(AnswerInputs())]
        summary = summarize_session(answers, wpms=[130, 150, None])
        confidences = [a["confidence"] for a in answers if a["confidence"] is not None]
        self.assertEqual(summary["confidence"], round(sum(confidences) / len(confidences)))
        self.assertIsNotNone(summary["confidence_variation"])
        self.assertEqual(summary["wpm"], 140)
        self.assertEqual(summary["gated_answers"], 0)  # none of these are gated

    def test_session_overall_counts_gated_answers_as_zero(self):
        good = _fake_answer(content=80, communication=70, confidence=75, overall=76, overall_gated=False)
        gated = _fake_answer(content=0, communication=60, confidence=65, overall=0, overall_gated=True)
        answers = [good, good, good, gated, gated]
        summary = summarize_session(answers)
        self.assertEqual(summary["gated_answers"], 2)
        self.assertEqual(summary["answers_counted"], 5)  # all 5 have a real (non-None) Overall
        self.assertEqual(summary["overall"], round((76 * 3 + 0 * 2) / 5))
        self.assertEqual(summary["content"], round((80 * 3 + 0 * 2) / 5))  # plain average, unaffected by gating
        self.assertEqual(summary["communication"], round((70 * 3 + 60 * 2) / 5))
        self.assertEqual(summary["confidence"], round((75 * 3 + 65 * 2) / 5))

    def test_session_overall_all_gated_is_zero(self):
        gated = _fake_answer(content=0, communication=50, confidence=55, overall=0, overall_gated=True)
        summary = summarize_session([gated, gated, gated])
        self.assertEqual(summary["overall"], 0)
        self.assertEqual(summary["gated_answers"], 3)
        self.assertEqual(summary["answers_counted"], 3)

    def test_session_overall_unevaluated_answer_not_counted_as_zero(self):
        good = _fake_answer(content=80, communication=70, confidence=75, overall=76, overall_gated=False)
        unevaluated = _fake_answer(content=None, communication=70, confidence=75, overall=None, overall_gated=False, status="failed")
        summary = summarize_session([good, good, unevaluated])
        # The unevaluated answer's missing Overall must be excluded from the
        # mean, not treated as a 0 — only 2 of 3 answers count toward it.
        self.assertEqual(summary["overall"], 76)
        self.assertEqual(summary["answers_counted"], 2)
        self.assertEqual(summary["gated_answers"], 0)

    def test_session_stays_provisional_while_an_answer_is_pending(self):
        good = _fake_answer(content=80, communication=70, confidence=75, overall=76, overall_gated=False)
        pending = _fake_answer(content=None, communication=70, confidence=75, overall=70, overall_gated=False, provisional=True, status="pending")
        summary = summarize_session([good, pending])
        self.assertTrue(summary["provisional"])

    def test_feedback_needs_two_evaluated_answers(self):
        one = [score_answer(speech())]
        self.assertFalse(session_feedback(one, summarize_session(one)["component_means"])["enough_data"])
        two = [score_answer(speech()), score_answer(speech(evaluation=ok_eval(2, 2, 2, 2)))]
        feedback = session_feedback(two, summarize_session(two)["component_means"])
        self.assertTrue(feedback["enough_data"])
        self.assertTrue(feedback["strengths"] and feedback["weaknesses"] and feedback["recommendations"])

    def test_legacy_session_scores_are_unavailable(self):
        self.assertIsNone(scoring.session_score({"confidenceScore": 77}, "confidenceScore"))
        self.assertEqual(scoring.session_score({"confidenceScore": 77, "scoringVersion": 1}, "confidenceScore"), 77)


class TranscriptMetricTests(unittest.TestCase):
    def setUp(self):
        from app.modules.voice import batch_analyzer

        self.metrics = batch_analyzer.transcript_metrics

    @staticmethod
    def timed(text, step=0.4, gaps=None):
        gaps = gaps or {}
        words, t = [], 0.5
        for index, word in enumerate(text.split()):
            t += gaps.get(index, 0)
            words.append({"word": word, "start": t, "end": t + step * 0.8})
            t += step
        return words

    def test_fillers_hedges_and_no_double_count(self):
        text = "um i think we should you know kind of maybe use caching i might be wrong but it is probably fine"
        m = self.metrics(self.timed(text), text)
        self.assertEqual(m["filler_count"], 3)  # um, you know, kind of
        self.assertEqual(m["hedge_count"], 4)  # i think, maybe, i might be wrong, probably

    def test_long_pause_uses_shared_threshold(self):
        text = " ".join(["word"] * 20)
        m = self.metrics(self.timed(text, gaps={5: K.LONG_PAUSE_S + 0.1, 12: K.LONG_PAUSE_S - 0.5}), text)
        self.assertEqual(m["long_pause_count"], 1)

    def test_wpm_from_timestamps_and_duration_fallback(self):
        text = " ".join(["word"] * 30)
        m = self.metrics(self.timed(text, step=0.5), text)
        self.assertEqual(m["wpm_source"], "timestamps")
        self.assertAlmostEqual(m["wpm"], 30 / ((29 * 0.5 + 0.4) / 60), delta=1)
        m = self.metrics([], text, duration_s=15)
        self.assertEqual(m["wpm_source"], "duration")
        self.assertAlmostEqual(m["wpm"], 120)
        self.assertIsNone(m["pause_rate"])  # no timestamps, no pauses

    def test_non_answer(self):
        self.assertTrue(self.metrics([], "I don't know.")["non_answer"])
        self.assertTrue(self.metrics([], "")["non_answer"])
        self.assertFalse(self.metrics([], "I would start by profiling the slow query")["non_answer"])


if __name__ == "__main__":
    unittest.main()
