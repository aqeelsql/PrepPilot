"""Live-transcript end-of-answer race fix (voice/websocket.py) and per-word
confidence extraction (voice/websocket.py + voice/stt_engine.py). No
network, no real Deepgram/FastAPI — FinalizeCoordinator and
drain_while_live are plain threading primitives, tested directly.
Run from backend/:  py -m unittest discover -s tests -t ."""

import queue
import threading
import time
import unittest
from types import SimpleNamespace

from app.modules.voice import stt_engine
from app.modules.voice.websocket import FinalizeCoordinator, drain_while_live, _extract_live_words


class FinalizeCoordinatorTests(unittest.TestCase):
    def test_final_observed_before_begin_is_ignored(self):
        coordinator = FinalizeCoordinator()
        coordinator.observe(is_final=True, speech_final=False)  # nothing pending yet
        self.assertFalse(coordinator.wait(timeout_s=0.05))

    def test_final_observed_after_begin_completes_immediately(self):
        coordinator = FinalizeCoordinator()
        coordinator.begin()
        coordinator.observe(is_final=True, speech_final=False)
        started = time.monotonic()
        self.assertTrue(coordinator.wait(timeout_s=1.0))
        self.assertLess(time.monotonic() - started, 0.1)  # didn't wait out the timeout

    def test_speech_final_also_completes_it(self):
        coordinator = FinalizeCoordinator()
        coordinator.begin()
        coordinator.observe(is_final=False, speech_final=True)
        self.assertTrue(coordinator.wait(timeout_s=0.5))

    def test_non_final_result_does_not_complete_it(self):
        coordinator = FinalizeCoordinator()
        coordinator.begin()
        coordinator.observe(is_final=False, speech_final=False)
        self.assertFalse(coordinator.wait(timeout_s=0.05))

    def test_times_out_when_nothing_arrives(self):
        coordinator = FinalizeCoordinator()
        coordinator.begin()
        started = time.monotonic()
        # Windows' default timer resolution (~15ms) makes a strict lower
        # bound on a 0.05s wait flaky; what actually matters is that it
        # times out (returns False) and doesn't hang well past its budget.
        self.assertFalse(coordinator.wait(timeout_s=0.05))
        self.assertLess(time.monotonic() - started, 0.5)

    def test_late_final_result_arriving_mid_wait_is_still_caught(self):
        """Simulates the real scenario this whole fix is for: the trailing
        final arrives from Deepgram's background thread a little while
        after the wait has already started, not before it."""
        coordinator = FinalizeCoordinator()
        coordinator.begin()

        def deliver_late_final():
            time.sleep(0.1)
            coordinator.observe(is_final=True, speech_final=False)

        threading.Thread(target=deliver_late_final, daemon=True).start()
        started = time.monotonic()
        self.assertTrue(coordinator.wait(timeout_s=1.0))
        elapsed = time.monotonic() - started
        self.assertGreaterEqual(elapsed, 0.1)
        self.assertLess(elapsed, 0.9)  # caught the late arrival, didn't wait out the full cap

    def test_second_begin_resets_for_a_new_wait(self):
        coordinator = FinalizeCoordinator()
        coordinator.begin()
        coordinator.observe(is_final=True, speech_final=False)
        self.assertTrue(coordinator.wait(timeout_s=0.5))
        # A later answer's finalize round trip must not spuriously complete
        # instantly just because a previous one already fired the event.
        coordinator.begin()
        self.assertFalse(coordinator.wait(timeout_s=0.05))


class DrainWhileLiveTests(unittest.TestCase):
    def test_sends_everything_queued_before_stop_was_set(self):
        pending = queue.Queue()
        for item in ("a", "b", "c"):
            pending.put(item)
        stop_event = threading.Event()
        stop_event.set()  # already "stopped" — queue still has items

        sent = []
        count, stopped_on_error = drain_while_live(pending, stop_event, sent.append, poll_s=0.01)

        self.assertEqual(sent, ["a", "b", "c"])
        self.assertEqual(count, 3)
        self.assertFalse(stopped_on_error)

    def test_waits_for_items_enqueued_after_the_loop_starts(self):
        """The actual bug scenario: connection.finish() (running on another
        thread, standing in for it here) enqueues a trailing item *after*
        the drain loop is already running but *before* stop_event is set —
        it must not be dropped."""
        pending = queue.Queue()
        stop_event = threading.Event()
        sent = []

        def enqueue_late_then_stop():
            time.sleep(0.05)
            pending.put("trailing_final")
            stop_event.set()

        threading.Thread(target=enqueue_late_then_stop, daemon=True).start()
        count, stopped_on_error = drain_while_live(pending, stop_event, sent.append, poll_s=0.01)

        self.assertEqual(sent, ["trailing_final"])
        self.assertEqual(count, 1)
        self.assertFalse(stopped_on_error)

    def test_stops_and_reports_on_send_failure(self):
        pending = queue.Queue()
        pending.put("x")
        stop_event = threading.Event()

        def failing_send(_payload):
            raise RuntimeError("socket closed")

        count, stopped_on_error = drain_while_live(pending, stop_event, failing_send, poll_s=0.01)

        self.assertEqual(count, 0)
        self.assertTrue(stopped_on_error)
        self.assertTrue(stop_event.is_set())

    def test_empty_queue_with_stop_already_set_returns_immediately(self):
        pending = queue.Queue()
        stop_event = threading.Event()
        stop_event.set()
        count, stopped_on_error = drain_while_live(pending, stop_event, lambda _p: None, poll_s=0.01)
        self.assertEqual(count, 0)
        self.assertFalse(stopped_on_error)


def _fake_live_word(word, start, end, confidence):
    return SimpleNamespace(word=word, punctuated_word=None, start=start, end=end, confidence=confidence)


def _fake_live_result(words):
    alternative = SimpleNamespace(words=words, transcript=" ".join(w.word for w in words))
    return SimpleNamespace(channel=SimpleNamespace(alternatives=[alternative]))


class ExtractLiveWordsConfidenceTests(unittest.TestCase):
    def test_confidence_is_extracted_per_word(self):
        result = _fake_live_result([
            _fake_live_word("hello", 0.0, 0.3, 0.98),
            _fake_live_word("world", 0.3, 0.6, 0.41),
        ])
        words = _extract_live_words(result)
        self.assertEqual([w["confidence"] for w in words], [0.98, 0.41])

    def test_missing_confidence_is_none_not_a_crash(self):
        word = SimpleNamespace(word="hi", punctuated_word=None, start=0.0, end=0.1)  # no .confidence attribute at all
        result = _fake_live_result([word])
        words = _extract_live_words(result)
        self.assertIsNone(words[0]["confidence"])


class ExtractWordsConfidenceTests(unittest.TestCase):
    def test_confidence_is_extracted_per_word(self):
        alternative = {
            "transcript": "hello world",
            "words": [
                {"word": "hello", "start": 0.0, "end": 0.3, "confidence": 0.95},
                {"word": "world", "start": 0.3, "end": 0.6, "confidence": 0.52},
            ],
        }
        words = stt_engine._extract_words(alternative)
        self.assertEqual([w["confidence"] for w in words], [0.95, 0.52])

    def test_missing_confidence_is_none(self):
        alternative = {"transcript": "hi", "words": [{"word": "hi", "start": 0.0, "end": 0.1}]}
        words = stt_engine._extract_words(alternative)
        self.assertIsNone(words[0]["confidence"])


if __name__ == "__main__":
    unittest.main()
