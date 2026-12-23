from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path


BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from fall_guard_backend.config import Settings  # noqa: E402


class SettingsTests(unittest.TestCase):
    def test_compose_environment_names_are_supported(self) -> None:
        env = {
            "FALL_GUARD_DATA_DIR": "runtime-data",
            "FALL_GUARD_MODEL_PATH": "models/videomae",
            "FALL_GUARD_THRESHOLD": "0.90",
            "FALL_GUARD_CONFIRM_SECONDS": "1.0",
            "FALL_GUARD_EVENT_COOLDOWN_SECONDS": "30",
            "FALL_GUARD_HOUSEHOLD_DEDUP_SECONDS": "31",
            "FALL_GUARD_PRE_ROLL_SECONDS": "15",
            "FALL_GUARD_POST_ROLL_SECONDS": "30",
            "FALL_GUARD_RETENTION_DAYS": "45",
            "FALL_GUARD_DISABLE_AUTH": "true",
            "FALL_GUARD_CAMERA_BRIDGE_STATUS_PATH": "host-state/bridge.json",
            "FALL_GUARD_CAMERA_BRIDGE_STATUS_STALE_SECONDS": "17",
            "FALL_GUARD_BARK_URL": "http://bark:8080",
            "FALL_GUARD_BARK_DEVICE_KEY": "device-key",
            "FALL_GUARD_BARK_LEVEL": "timeSensitive",
            "FALL_GUARD_CAMERAS_JSON": json.dumps(
                [{"id": "living-room", "name": "客厅", "source": "rtsp://mediamtx:8554/living-room"}]
            ),
        }
        settings = Settings.from_env(env)
        self.assertEqual(settings.threshold, 0.90)
        self.assertEqual(settings.confirm_seconds, 1.0)
        self.assertEqual(settings.household_dedup_seconds, 31.0)
        self.assertEqual(settings.retention_days, 45)
        self.assertTrue(settings.auth_disabled)
        self.assertEqual(settings.cameras[0].source_kind, "rtsp")
        self.assertEqual(settings.camera_bridge_status_path, Path("host-state/bridge.json"))
        self.assertEqual(settings.camera_bridge_status_stale_seconds, 17.0)
        self.assertEqual(settings.bark_url, "http://bark:8080")
        self.assertEqual(settings.bark_device_key, "device-key")

    def test_duplicate_camera_ids_are_rejected(self) -> None:
        cameras = [
            {"id": "same", "source": "mock://one"},
            {"id": "same", "source": "mock://two"},
        ]
        with self.assertRaises(ValueError):
            Settings.from_env({"FALL_GUARD_CAMERAS_JSON": json.dumps(cameras)})

    def test_public_dict_uses_frontend_contract_names(self) -> None:
        payload = Settings().public_dict()
        self.assertEqual(payload["confirm_span_seconds"], 1.0)
        self.assertEqual(payload["merge_gap_seconds"], 1.0)
        self.assertEqual(payload["cooldown_seconds"], 30.0)

    def test_bridge_status_path_defaults_under_data_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            settings = Settings(data_dir=data_dir)
            self.assertEqual(settings.camera_bridge_status_path, data_dir / "host-camera-status.json")

    def test_bridge_status_stale_seconds_must_be_positive(self) -> None:
        with self.assertRaises(ValueError):
            Settings(camera_bridge_status_stale_seconds=0).validate()

    def test_bark_level_must_be_supported(self) -> None:
        with self.assertRaises(ValueError):
            Settings(bark_level="urgent").validate()


if __name__ == "__main__":
    unittest.main()
