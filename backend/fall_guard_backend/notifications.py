from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from typing import Any, Protocol

from .config import Settings
from .storage import Storage


@dataclass(frozen=True, slots=True)
class NotificationResult:
    channel: str
    ok: bool
    status_code: int | None = None
    error: str = ""
    attempts: int = 1


class NotificationAdapter(Protocol):
    name: str

    def send(self, title: str, message: str, url: str = "", context: dict[str, Any] | None = None) -> NotificationResult: ...


class GenericWebhookAdapter:
    name = "webhook"

    def __init__(self, url: str, timeout: float = 8.0) -> None:
        self.url = url
        self.timeout = timeout

    def send(self, title: str, message: str, url: str = "", context: dict[str, Any] | None = None) -> NotificationResult:
        payload = json.dumps(
            {"title": title, "message": message, "url": url, "event": context or {}},
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(self.url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        return _request(self.name, request, self.timeout)


class NtfyAdapter:
    name = "ntfy"

    def __init__(self, base_url: str, topic: str, token: str = "", timeout: float = 8.0) -> None:
        self.url = f"{base_url.rstrip('/')}/{urllib.parse.quote(topic, safe='')}"
        self.token = token
        self.timeout = timeout

    def send(self, title: str, message: str, url: str = "", context: dict[str, Any] | None = None) -> NotificationResult:
        query = {"title": title}
        if url:
            query["click"] = url
        target = self.url + "?" + urllib.parse.urlencode(query)
        headers = {"Content-Type": "text/plain; charset=utf-8"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(target, data=message.encode("utf-8"), headers=headers, method="POST")
        return _request(self.name, request, self.timeout)


class BarkAdapter:
    name = "bark"

    def __init__(
        self,
        base_url: str,
        device_key: str,
        username: str = "",
        password: str = "",
        level: str = "timeSensitive",
        timeout: float = 8.0,
    ) -> None:
        self.url = f"{base_url.rstrip('/')}/push"
        self.device_key = device_key
        self.username = username
        self.password = password
        self.level = level
        self.timeout = timeout

    def send(
        self,
        title: str,
        message: str,
        url: str = "",
        context: dict[str, Any] | None = None,
    ) -> NotificationResult:
        payload: dict[str, Any] = {
            "title": title,
            "body": message,
            "device_key": self.device_key,
            "level": self.level,
            "group": "Fall Guard",
            "isArchive": "1",
        }
        if url:
            payload["url"] = url
        event_id = str((context or {}).get("id") or "")
        if event_id:
            payload["id"] = event_id
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if self.username or self.password:
            token = base64.b64encode(f"{self.username}:{self.password}".encode("utf-8")).decode("ascii")
            headers["Authorization"] = f"Basic {token}"
        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        return _request(self.name, request, self.timeout)


class TelegramAdapter:
    name = "telegram"

    def __init__(self, bot_token: str, chat_id: str, timeout: float = 8.0) -> None:
        self.url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        self.chat_id = chat_id
        self.timeout = timeout

    def send(self, title: str, message: str, url: str = "", context: dict[str, Any] | None = None) -> NotificationResult:
        text = f"{title}\n{message}" + (f"\n{url}" if url else "")
        data = urllib.parse.urlencode({"chat_id": self.chat_id, "text": text}).encode("utf-8")
        request = urllib.request.Request(self.url, data=data, method="POST")
        return _request(self.name, request, self.timeout)


def _request(channel: str, request: urllib.request.Request, timeout: float) -> NotificationResult:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            code = int(response.status)
        return NotificationResult(channel, 200 <= code < 300, code, "" if 200 <= code < 300 else f"HTTP {code}")
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        return NotificationResult(channel, False, code, f"HTTP {code}")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return NotificationResult(channel, False, None, f"{type(exc).__name__}: {exc}")


class NotificationManager:
    def __init__(self, settings: Settings, storage: Storage) -> None:
        self.storage = storage
        self.adapters: dict[str, NotificationAdapter] = {}
        if settings.ntfy_url and settings.ntfy_topic:
            self.adapters["ntfy"] = NtfyAdapter(settings.ntfy_url, settings.ntfy_topic, settings.ntfy_token)
        if settings.bark_url and settings.bark_device_key:
            self.adapters["bark"] = BarkAdapter(
                settings.bark_url,
                settings.bark_device_key,
                settings.bark_username,
                settings.bark_password,
                settings.bark_level,
            )
        if settings.telegram_bot_token and settings.telegram_chat_id:
            self.adapters["telegram"] = TelegramAdapter(settings.telegram_bot_token, settings.telegram_chat_id)
        if settings.webhook_url:
            self.adapters["webhook"] = GenericWebhookAdapter(settings.webhook_url)
        self.executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="notification")

    def send_event(self, event: dict[str, Any]) -> None:
        title = f"疑似跌倒 · {event['camera_name']}"
        message = (
            f"事件 {event['id']}，时间 {event['alerted_at']}，"
            f"pFall={float(event['max_score']):.3f}。请远程查看并确认安全。"
        )
        url = str(event.get("review_url") or event.get("detail_url") or "")
        for adapter in self.adapters.values():
            future = self.executor.submit(self._send_with_retry, adapter, title, message, url, event, event.get("id"))
            future.add_done_callback(lambda done, event_id=event.get("id"): self._record(done, event_id))

    def test(self, channel: str = "all") -> dict[str, Any]:
        selected = self.adapters if channel == "all" else {channel: self.adapters[channel]} if channel in self.adapters else {}
        if not selected:
            return {"ok": False, "channel": channel, "results": [], "error": "no matching notification channel configured"}
        results = [
            self._send_with_retry(adapter, "Fall Guard test", "这是一条测试通知。", "", {"test": True}, None)
            for adapter in selected.values()
        ]
        return {"ok": all(result.ok for result in results), "channel": channel, "results": [asdict(result) for result in results]}

    def configured_channels(self) -> list[str]:
        return sorted(self.adapters)

    def close(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)

    def _record(self, future: Future[NotificationResult], event_id: str | None) -> None:
        try:
            future.result()
        except Exception as exc:
            self.storage.add_notification("unknown", "failed", event_id=event_id, error=f"{type(exc).__name__}: {exc}")

    def _send_with_retry(
        self,
        adapter: NotificationAdapter,
        title: str,
        message: str,
        url: str,
        context: dict[str, Any],
        event_id: str | None,
    ) -> NotificationResult:
        delays = (0.0, 5.0, 30.0)
        result = NotificationResult(getattr(adapter, "name", "unknown"), False, error="not attempted")
        for attempt, delay in enumerate(delays, start=1):
            if delay:
                time.sleep(delay)
            result = replace(adapter.send(title, message, url, context), attempts=attempt)
            self.storage.add_notification(
                result.channel,
                "sent" if result.ok else "failed",
                event_id=event_id,
                error=f"attempt {attempt}: {result.error}" if result.error else f"attempt {attempt}",
            )
            if result.ok:
                return result
            if result.status_code is not None and 400 <= result.status_code < 500 and result.status_code != 429:
                return result
        return result
