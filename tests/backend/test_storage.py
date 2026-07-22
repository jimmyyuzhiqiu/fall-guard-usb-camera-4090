from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from fall_guard_backend.storage import Storage  # noqa: E402


class StorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.temp.name) / "fall_guard.sqlite3")

    def tearDown(self) -> None:
        self.storage.close()
        self.temp.cleanup()

    def test_wal_is_enabled(self) -> None:
        self.assertEqual(self.storage.journal_mode, "wal")

    def test_event_feedback_resolution_and_scores_round_trip(self) -> None:
        event = self.storage.create_event(
            event_id="event-1",
            camera_id="living-room",
            camera_name="客厅",
            started_at="2026-07-19T10:00:00+00:00",
            alerted_at="2026-07-19T10:00:01+00:00",
            max_score=0.97,
        )
        self.assertEqual(event["status"], "open")
        self.storage.add_scores("event-1", [("2026-07-19T10:00:00+00:00", 0.91), ("2026-07-19T10:00:01+00:00", 0.97)])
        feedback = self.storage.set_feedback("event-1", "acceptable_rapid_motion", "速度异常，可接受报警")
        self.assertEqual(feedback["feedback"], "acceptable_rapid_motion")
        resolved = self.storage.resolve_event("event-1", "已远程确认安全")
        self.assertEqual(resolved["status"], "resolved")
        detail = self.storage.get_event("event-1", include_related=True)
        self.assertEqual(len(detail["scores"]), 2)
        self.assertEqual(self.storage.event_count("open"), 0)

    def test_settings_round_trip(self) -> None:
        self.storage.save_settings({"threshold": 0.925, "retention_days": 7})
        self.assertEqual(self.storage.load_settings(), {"threshold": 0.925, "retention_days": 7})
        self.storage.save_settings({"threshold": 0.90})
        self.assertEqual(self.storage.load_settings()["threshold"], 0.90)


if __name__ == "__main__":
    unittest.main()
