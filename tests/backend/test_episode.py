from __future__ import annotations

import sys
import unittest
from pathlib import Path


BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from fall_guard_backend.episode import FallEpisodeTracker  # noqa: E402


class FallEpisodeTrackerTests(unittest.TestCase):
    def test_three_nominal_half_second_windows_alarm_at_one_second_span(self) -> None:
        tracker = FallEpisodeTracker()
        self.assertFalse(tracker.update(0.0, 0.91).alarm)
        self.assertFalse(tracker.update(0.5, 0.95).alarm)
        decision = tracker.update(1.0, 0.93)
        self.assertTrue(decision.alarm)
        self.assertEqual(decision.state, "alarm")
        self.assertAlmostEqual(decision.episode_span_seconds, 1.0)

    def test_score_below_threshold_does_not_become_candidate(self) -> None:
        tracker = FallEpisodeTracker()
        for index in range(10):
            self.assertFalse(tracker.update(index * 0.5, 0.899).alarm)
        self.assertEqual(tracker.state, "normal")

    def test_hits_exactly_one_second_apart_are_merged(self) -> None:
        tracker = FallEpisodeTracker()
        tracker.update(0.0, 0.95)
        tracker.update(0.5, 0.2)
        decision = tracker.update(1.0, 0.96)
        self.assertTrue(decision.alarm)

    def test_gap_greater_than_one_second_starts_new_episode(self) -> None:
        tracker = FallEpisodeTracker()
        tracker.update(0.0, 0.95)
        ended = tracker.update(1.01, 0.2)
        self.assertTrue(ended.episode_ended)
        restarted = tracker.update(1.5, 0.95)
        self.assertTrue(restarted.episode_started)
        self.assertFalse(restarted.alarm)

    def test_second_episode_is_suppressed_during_cooldown(self) -> None:
        tracker = FallEpisodeTracker(cooldown_seconds=30.0)
        tracker.update(0.0, 0.95)
        self.assertTrue(tracker.update(1.0, 0.95).alarm)
        tracker.update(2.1, 0.1)
        tracker.update(3.0, 0.95)
        decision = tracker.update(4.0, 0.95)
        self.assertFalse(decision.alarm)
        self.assertTrue(decision.suppressed_by_cooldown)

    def test_out_of_order_timestamp_is_rejected(self) -> None:
        tracker = FallEpisodeTracker()
        tracker.update(1.0, 0.2)
        with self.assertRaises(ValueError):
            tracker.update(0.9, 0.2)


if __name__ == "__main__":
    unittest.main()
