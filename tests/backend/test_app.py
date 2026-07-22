from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path


BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

try:
    from fastapi.testclient import TestClient
    from fall_guard_backend.app import create_app
    from fall_guard_backend.config import Settings

    FASTAPI_AVAILABLE = True
except ImportError:
    FASTAPI_AVAILABLE = False


@unittest.skipUnless(FASTAPI_AVAILABLE, "FastAPI test dependencies are optional for core tests")
class AppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        settings = Settings(data_dir=Path(self.temp.name), auth_disabled=True)
        self.app = create_app(settings=settings)
        self.client_context = TestClient(self.app)
        self.client = self.client_context.__enter__()

    def tearDown(self) -> None:
        self.client_context.__exit__(None, None, None)
        self.temp.cleanup()

    def test_health_camera_snapshot_and_frontend_aliases(self) -> None:
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["database"]["journal_mode"], "wal")
        cameras = self.client.get("/api/v1/cameras")
        self.assertEqual(cameras.status_code, 200)
        self.assertEqual(cameras.json()["total"], 2)
        snapshot = self.client.get("/api/v1/cameras/living-room/snapshot")
        self.assertEqual(snapshot.status_code, 200)
        self.assertEqual(snapshot.headers["content-type"], "image/jpeg")

    def test_event_feedback_resolve_and_settings(self) -> None:
        self.app.state.storage.create_event(
            event_id="event-api",
            camera_id="living-room",
            camera_name="客厅",
            started_at="2026-07-19T10:00:00+00:00",
            alerted_at="2026-07-19T10:00:01+00:00",
            max_score=0.96,
        )
        listing = self.client.get("/api/v1/events").json()
        self.assertEqual(listing["total"], 1)
        feedback = self.client.post(
            "/api/v1/events/event-api/feedback",
            json={"label": "acceptable_rapid_motion", "note": "可接受"},
        )
        self.assertEqual(feedback.status_code, 200)
        self.assertEqual(feedback.json()["feedback"], "acceptable_rapid_motion")
        resolved = self.client.post("/api/v1/events/event-api/resolve", json={"note": "安全"})
        self.assertEqual(resolved.status_code, 200)
        self.assertEqual(resolved.json()["status"], "resolved")
        updated = self.client.put("/api/v1/settings", json={"threshold": 0.925})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["threshold"], 0.925)

    def test_host_camera_status_aliases_return_sanitized_report(self) -> None:
        status_path = self.app.state.settings.camera_bridge_status_path
        assert status_path is not None
        status_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "status": "ready",
                    "auto_discovery": True,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "scan_interval_seconds": 2,
                    "message": "自动发现正常",
                    "slots": [
                        {
                            "slot_id": "living-room",
                            "room": "伪造房间名",
                            "mode": "auto",
                            "status": "streaming",
                            "device_name": "USB Camera",
                            "device_id": "sha256:" + "b" * 64,
                            "device_kind": "usb",
                        }
                    ],
                    "devices": [],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        for route in ("/api/host-cameras", "/api/v1/host-cameras"):
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["status"], "ready")
                self.assertEqual(response.json()["slots"][0]["room"], "客厅")

    def test_host_camera_status_requires_admin_session(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(
                data_dir=Path(directory),
                auth_disabled=False,
                admin_password="test-password",
                secret_key="test-secret-key-with-enough-entropy",
            )
            protected_app = create_app(settings=settings)
            with TestClient(protected_app) as client:
                self.assertEqual(client.get("/api/v1/host-cameras").status_code, 401)
                login = client.post("/api/auth/login", json={"password": "test-password"})
                self.assertEqual(login.status_code, 200)
                self.assertEqual(client.get("/api/v1/host-cameras").status_code, 200)


if __name__ == "__main__":
    unittest.main()
