from __future__ import annotations

import asyncio
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch


BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from fall_guard_backend.config import CameraConfig, Settings  # noqa: E402
from fall_guard_backend.runtime import (  # noqa: E402
    CameraRuntime,
    CameraWorker,
    EvidenceSession,
    JpegFrame,
    OpenCVSource,
)
from fall_guard_backend.storage import Storage  # noqa: E402


class CameraRuntimeMaintenanceTests(unittest.TestCase):
    def test_retention_removes_only_expired_event_directory_and_database_row(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(data_dir=Path(directory), cameras=[], engine="mock", retention_days=1)
            settings.ensure_directories()
            storage = Storage(settings.db_path)
            event_id = "expired-event"
            event_dir = settings.evidence_dir / "2020-01-01" / event_id
            event_dir.mkdir(parents=True)
            snapshot = event_dir / "snapshot.jpg"
            snapshot.write_bytes(b"jpeg")
            outside = Path(directory) / "must-stay.txt"
            outside.write_text("safe", encoding="utf-8")
            storage.create_event(
                event_id=event_id,
                camera_id="living-room",
                camera_name="客厅",
                started_at="2020-01-01T00:00:00+00:00",
                alerted_at="2020-01-01T00:00:01+00:00",
                max_score=0.95,
                snapshot_path=str(snapshot),
            )
            runtime = CameraRuntime(settings, storage)
            runtime._cleanup_expired()
            self.assertIsNone(storage.get_event(event_id))
            self.assertFalse(event_dir.exists())
            self.assertTrue(outside.exists())
            asyncio.run(runtime.stop())
            storage.close()

    def test_opencv_open_failure_does_not_expose_rtsp_credentials(self) -> None:
        class ClosedCapture:
            def set(self, *_args):
                return True

            def isOpened(self):
                return False

            def release(self):
                return None

        fake_cv2 = types.SimpleNamespace(
            CAP_PROP_BUFFERSIZE=38,
            VideoCapture=lambda _source: ClosedCapture(),
        )
        camera = CameraConfig(
            id="cam1",
            name="客厅",
            source="rtsp://reader:VERY_SECRET_PASSWORD@mediamtx:8554/cam1",
            loop_file=False,
        )

        with patch.dict(sys.modules, {"cv2": fake_cv2}):
            with self.assertRaises(RuntimeError) as raised:
                OpenCVSource(camera).open()

        message = str(raised.exception)
        self.assertNotIn("VERY_SECRET_PASSWORD", message)
        self.assertNotIn("rtsp://", message)
        self.assertIn("configured rtsp camera source", message)

    def test_disconnect_invalidates_frames_resets_tracker_and_finishes_evidence(self) -> None:
        class RecordingExecutor:
            def __init__(self) -> None:
                self.calls = []

            def submit(self, function, *args):
                self.calls.append((function, args))

        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(
                data_dir=Path(directory),
                cameras=[CameraConfig("cam1", "客厅", "mock://cam1")],
                engine="mock",
            )
            settings.ensure_directories()
            storage = Storage(settings.db_path)
            executor = RecordingExecutor()
            worker = CameraWorker(
                settings.cameras[0],
                settings,
                storage,
                object(),
                lambda _event_type, _data: None,
                executor,
            )
            worker.latest_frame = object()
            worker.latest_jpeg = b"old-jpeg"
            worker.runtime.update(
                status="online",
                last_frame_at="2026-07-22T10:30:00Z",
                observed_fps=15.0,
                fall_score=0.96,
                model_state="suspicious",
                inference_latency_ms=70.0,
            )
            worker.tracker.update(1.0, 0.96)
            evidence = JpegFrame(1.0, "2026-07-22T10:30:00Z", b"jpeg")
            worker.prebuffer.append(evidence)
            worker.score_history.append((1.0, evidence.captured_at, 0.96))
            worker.display_score_history.append((time.monotonic(), 0.96))
            session = EvidenceSession("event-1", deadline=2.0, frames=[evidence])
            worker.session = session

            worker._mark_disconnected("camera source unavailable")

            self.assertIsNone(worker.snapshot())
            self.assertIsNone(worker.latest_frame)
            self.assertEqual(worker.public()["status"], "offline")
            self.assertEqual(worker.public()["observed_fps"], 0.0)
            self.assertEqual(worker.public()["fall_score"], 0.0)
            self.assertEqual(worker.tracker.state, "normal")
            self.assertEqual(len(worker.prebuffer), 0)
            self.assertEqual(len(worker.score_history), 0)
            self.assertEqual(len(worker.display_score_history), 0)
            self.assertIsNone(worker.session)
            self.assertEqual(len(executor.calls), 1)
            self.assertEqual(executor.calls[0][0].__name__, "_finalize_clip")
            self.assertIs(executor.calls[0][1][0], session)
            storage.close()

    def test_public_timeline_uses_real_recent_scores_and_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(
                data_dir=Path(directory),
                cameras=[CameraConfig("cam1", "客厅", "mock://cam1")],
                engine="mock",
                threshold=0.9,
            )
            settings.ensure_directories()
            storage = Storage(settings.db_path)
            worker = CameraWorker(
                settings.cameras[0],
                settings,
                storage,
                object(),
                lambda _event_type, _data: None,
                object(),
            )
            now = time.monotonic()
            worker.display_score_history.extend([(now - 1.0, 0.95), (now - 20.0, 0.2)])

            timeline = worker.public()["timeline"]

            self.assertEqual(len(timeline), 42)
            self.assertEqual(timeline[-1], "warning")
            self.assertEqual(timeline[0], "gap")
            storage.close()


if __name__ == "__main__":
    unittest.main()
