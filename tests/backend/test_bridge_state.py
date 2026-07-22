from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from fall_guard_backend.bridge_state import HostCameraStatusReader, MAX_STATUS_BYTES  # noqa: E402


class HostCameraStatusReaderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "host-camera-status.json"
        self.now = datetime(2026, 7, 22, 10, 30, tzinfo=timezone.utc)
        self.reader = HostCameraStatusReader(
            self.path,
            stale_seconds=15.0,
            slot_rooms={"cam1": "客厅", "cam2": "书房"},
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _write(self, payload: dict) -> None:
        self.path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def _valid_payload(self) -> dict:
        device_id = "sha256:" + "a" * 64
        return {
            "schema_version": 1,
            "status": "ready",
            "auto_discovery": True,
            "updated_at": self.now.isoformat(),
            "scan_interval_seconds": 2,
            "message": "两路摄像头桥已就绪",
            "slots": [
                {
                    "slot_id": "cam1",
                    "room": "不可信房间名",
                    "mode": "auto",
                    "status": "streaming",
                    "device_name": "USB Camera",
                    "device_id": device_id,
                    "device_kind": "usb",
                    "last_seen_at": self.now.isoformat(),
                }
            ],
            "devices": [
                {
                    "id": device_id,
                    "name": "USB Camera",
                    "kind": "usb",
                    "eligible": True,
                    "assigned_slot": "cam1",
                }
            ],
        }

    def test_missing_file_is_not_reporting(self) -> None:
        report = self.reader.read(now=self.now)
        self.assertEqual(report["status"], "not_reporting")
        self.assertEqual(report["slots"], [])
        self.assertIsNone(report["updated_at"])

    def test_valid_report_is_whitelisted_and_uses_configured_room(self) -> None:
        payload = self._valid_payload()
        payload["raw_pnp_id"] = r"USB\VID_1234&PID_5678\SERIAL"
        payload["pid"] = 4242
        payload["slots"][0]["rtsp_url"] = "rtsp://reader:secret@host/cam1"
        payload["slots"][0]["stderr"] = "private process output"
        self._write(payload)

        report = self.reader.read(now=self.now)

        self.assertEqual(report["status"], "ready")
        self.assertTrue(report["auto_discovery"])
        self.assertEqual(report["scan_interval_seconds"], 2.0)
        self.assertEqual(report["slots"][0]["room"], "客厅")
        self.assertEqual(report["slots"][0]["device_kind"], "physical")
        self.assertEqual(report["devices"][0]["kind"], "physical")
        self.assertNotIn("raw_pnp_id", report)
        self.assertNotIn("rtsp_url", report["slots"][0])
        self.assertNotIn("stderr", report["slots"][0])

    def test_sensitive_text_and_raw_device_ids_do_not_escape(self) -> None:
        payload = self._valid_payload()
        payload["message"] = (
            r"rtsp://reader:TOPSECRET@127.0.0.1:8554/cam1 "
            r"password=SECONDSECRET pid=991 USB\VID_1234&PID_5678\SERIAL stderr=PRIVATE"
        )
        payload["slots"][0]["device_name"] = r"Camera USB\VID_9999&PID_0001\RAW"
        payload["slots"][0]["device_id"] = r"USB\VID_9999&PID_0001\RAW"
        payload["slots"][0]["last_error"] = "open rtsp://u:THIRDSECRET@host/cam1 failed"
        payload["devices"].append(
            {
                "id": r"@device_pnp_\\?\usb#vid_1234",
                "name": "raw",
                "kind": "usb",
                "eligible": True,
            }
        )
        self._write(payload)

        encoded = json.dumps(self.reader.read(now=self.now), ensure_ascii=False)

        for secret in ("TOPSECRET", "SECONDSECRET", "THIRDSECRET", "PRIVATE"):
            self.assertNotIn(secret, encoded)
        self.assertNotIn("rtsp://", encoded)
        self.assertNotIn(r"USB\VID_", encoded)
        self.assertNotIn("@device_pnp_", encoded)
        self.assertNotIn("device_id", self.reader.read(now=self.now)["slots"][0])
        self.assertEqual(len(self.reader.read(now=self.now)["devices"]), 1)

    def test_old_report_is_marked_stale(self) -> None:
        payload = self._valid_payload()
        payload["updated_at"] = (self.now - timedelta(seconds=16)).isoformat()
        self._write(payload)

        report = self.reader.read(now=self.now)

        self.assertEqual(report["status"], "stale")
        self.assertIn("过期", report["message"])

    def test_invalid_schema_timestamp_and_oversized_file_fail_closed(self) -> None:
        cases = [
            {"schema_version": 2, "status": "ready", "updated_at": self.now.isoformat()},
            {"schema_version": 1, "status": "ready", "updated_at": "not-a-time"},
            {"schema_version": 1, "status": "invented", "updated_at": self.now.isoformat()},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                self._write(payload)
                self.assertEqual(self.reader.read(now=self.now)["status"], "error")

        self.path.write_text("{partial", encoding="utf-8")
        self.assertEqual(self.reader.read(now=self.now)["status"], "error")

        self.path.write_bytes(b"x" * (MAX_STATUS_BYTES + 1))
        self.assertEqual(self.reader.read(now=self.now)["status"], "error")

    def test_unknown_slots_and_invalid_enums_are_removed(self) -> None:
        payload = self._valid_payload()
        payload["slots"].extend(
            [
                {"slot_id": "cam3", "room": "未知", "mode": "auto", "status": "streaming"},
                {"slot_id": "cam2", "room": "书房", "mode": "shell", "status": "running"},
            ]
        )
        self._write(payload)

        report = self.reader.read(now=self.now)

        self.assertEqual([slot["slot_id"] for slot in report["slots"]], ["cam1"])


if __name__ == "__main__":
    unittest.main()
