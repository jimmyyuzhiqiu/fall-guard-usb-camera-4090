from __future__ import annotations

import sys
import unittest
import urllib.error
import urllib.request
import json
from pathlib import Path
from unittest.mock import Mock, patch


BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from fall_guard_backend.notifications import (  # noqa: E402
    BarkAdapter,
    NotificationManager,
    NotificationResult,
    _request,
)


class RecordingStorage:
    def __init__(self) -> None:
        self.records: list[dict[str, object]] = []

    def add_notification(
        self,
        channel: str,
        status: str,
        *,
        event_id: str | None = None,
        error: str = "",
    ) -> None:
        self.records.append(
            {
                "channel": channel,
                "status": status,
                "event_id": event_id,
                "error": error,
            }
        )


class NotificationsTests(unittest.TestCase):
    def test_bark_posts_secret_in_json_not_url(self) -> None:
        adapter = BarkAdapter(
            "http://bark:8080/",
            "device-secret",
            "fallguard",
            "basic-secret",
        )
        response = Mock()
        response.status = 200
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)

        with patch("fall_guard_backend.notifications.urllib.request.urlopen", return_value=response) as open_url:
            result = adapter.send(
                "疑似跌倒",
                "请远程查看",
                "https://guard.example/event/1",
                {"id": "event-1"},
            )

        self.assertTrue(result.ok)
        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "http://bark:8080/push")
        self.assertNotIn("device-secret", request.full_url)
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["device_key"], "device-secret")
        self.assertEqual(payload["level"], "timeSensitive")
        self.assertEqual(payload["id"], "event-1")
        self.assertEqual(payload["isArchive"], "1")
        self.assertTrue(request.get_header("Authorization").startswith("Basic "))

    def test_http_error_preserves_status_code(self) -> None:
        request = urllib.request.Request("https://example.invalid/fall-guard", method="POST")
        error = urllib.error.HTTPError(request.full_url, 401, "Unauthorized", None, None)

        with patch("fall_guard_backend.notifications.urllib.request.urlopen", side_effect=error):
            result = _request("ntfy", request, timeout=0.1)

        self.assertEqual(
            result,
            NotificationResult(
                channel="ntfy",
                ok=False,
                status_code=401,
                error="HTTP 401",
            ),
        )

    def test_explicit_client_error_is_not_retried(self) -> None:
        storage = RecordingStorage()
        manager = NotificationManager.__new__(NotificationManager)
        manager.storage = storage
        adapter = Mock()
        adapter.name = "ntfy"
        adapter.send.return_value = NotificationResult(
            channel="ntfy",
            ok=False,
            status_code=401,
            error="HTTP 401",
        )

        with patch("fall_guard_backend.notifications.time.sleep") as sleep:
            result = manager._send_with_retry(
                adapter,
                "Fall Guard test",
                "Test notification",
                "",
                {"test": True},
                None,
            )

        self.assertFalse(result.ok)
        self.assertEqual(result.status_code, 401)
        self.assertEqual(result.attempts, 1)
        adapter.send.assert_called_once()
        sleep.assert_not_called()
        self.assertEqual(len(storage.records), 1)
        self.assertEqual(storage.records[0]["status"], "failed")
        self.assertEqual(storage.records[0]["error"], "attempt 1: HTTP 401")


if __name__ == "__main__":
    unittest.main()
