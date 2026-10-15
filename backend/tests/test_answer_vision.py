"""Per-answer camera data: validation (vision/service.py) and its effect on
scoring. Run from backend/:  py -m unittest discover -s tests -t ."""

import copy
import unittest

from app.modules.vision.service import validate_answer_vision
from app.shared.scoring import AnswerInputs, score_answer

VALID = {
    "question_index": 2,
    "duration_ms": 60000,
    "frames_sampled": 380,
    "face_visible_ratio": 0.97,
    "eye_contact_ratio": 0.72,
    "eyes_closed_ratio": 0.04,
    "nervousness_score": 0.31,
    "nervousness_subscores": {"blink_rate": 0.4, "brow_tension": 0.2, "gaze_aversion": 0.28},
    "expression_distribution": {"neutral": 0.6, "confident": 0.3, "nervous": 0.1, "stressed": 0.0},
    "posture_drift_count": 3,
    "events": {
        "gaze_away": {"count": 4, "total_ms": 9100},
        "face_lost": {"count": 0, "total_ms": 0},
        "posture_drift": {"count": 3, "total_ms": 12000},
    },
}


def with_change(path, value):
    payload = copy.deepcopy(VALID)
    target = payload
    for key in path[:-1]:
        target = target[key]
    if value is KeyError:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return payload


class ValidationTests(unittest.TestCase):
    def test_valid_payload(self):
        vision = validate_answer_vision(VALID)
        self.assertEqual(vision["eye_contact_ratio"], 0.72)
        self.assertEqual(vision["posture_drifts_per_min"], 3.0)
        self.assertEqual(vision["events"]["gaze_away"], {"count": 4, "total_ms": 9100})

    def test_invalid_payloads_become_none_not_defaults(self):
        cases = {
            "missing": None,
            "not an object": "nope",
            "too few frames": with_change(("frames_sampled",), 5),
            "ratio out of range": with_change(("eye_contact_ratio",), 1.4),
            "ratio missing": with_change(("eye_contact_ratio",), KeyError),
            "bool as number": with_change(("eyes_closed_ratio",), True),
            "subscore missing": with_change(("nervousness_subscores", "brow_tension"), KeyError),
            "negative count": with_change(("events", "gaze_away", "count"), -1),
            "event missing": with_change(("events", "face_lost"), KeyError),
            "zero duration": with_change(("duration_ms",), 0),
        }
        for name, payload in cases.items():
            self.assertIsNone(validate_answer_vision(payload), name)


class ScoringWithCameraTests(unittest.TestCase):
    def inputs(self, vision):
        return AnswerInputs(
            word_count=120, wpm=135, filler_rate=0.5, pause_rate=0.0, hedge_rate=0.5, latency_s=2.0,
            pitch_st=2.5, energy_cv=0.35, voiced_s=40.0, loudness_dbfs=-28.0,
            eye_contact_ratio=vision and vision["eye_contact_ratio"],
            blink_rate_sub=vision and vision["nervousness_subscores"]["blink_rate"],
            brow_tension_sub=vision and vision["nervousness_subscores"]["brow_tension"],
            posture_flags_per_min=vision and vision["posture_drifts_per_min"],
            vision_events=vision and vision["events"],
            evaluation={"status": "pending"},
        )

    def test_camera_gives_full_confidence_coverage_and_events(self):
        scores = score_answer(self.inputs(validate_answer_vision(VALID)))
        self.assertEqual(scores["coverage"]["confidence"], 1.0)
        self.assertNotIn("vision_missing", scores["flags"])
        self.assertEqual(scores["events"]["gaze_away"]["count"], 4)
        for name in ("s_eye", "s_calm", "s_post"):
            self.assertIsNotNone(scores["components"][name]["score"], name)

    def test_more_eye_contact_raises_confidence(self):
        low = score_answer(self.inputs(validate_answer_vision(with_change(("eye_contact_ratio",), 0.35))))
        high = score_answer(self.inputs(validate_answer_vision(with_change(("eye_contact_ratio",), 0.85))))
        self.assertGreater(high["confidence"], low["confidence"])

    def test_posture_drifts_lower_confidence(self):
        steady = score_answer(self.inputs(validate_answer_vision(with_change(("posture_drift_count",), 0))))
        drifting = score_answer(self.inputs(validate_answer_vision(with_change(("posture_drift_count",), 6))))
        self.assertGreater(steady["confidence"], drifting["confidence"])

    def test_no_camera_is_flagged_and_partial(self):
        scores = score_answer(self.inputs(None))
        self.assertEqual(scores["coverage"]["confidence"], 0.55)
        self.assertIn("vision_missing", scores["flags"])
        self.assertEqual(scores["events"], {})


if __name__ == "__main__":
    unittest.main()
