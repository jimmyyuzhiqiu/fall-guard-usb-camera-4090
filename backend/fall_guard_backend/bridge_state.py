from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


SCHEMA_VERSION = 1
MAX_STATUS_BYTES = 64 * 1024
MAX_SLOTS = 16
MAX_DEVICES = 64

_REPORT_STATUSES = {"not_reporting", "scanning", "ready", "degraded", "error", "stale"}
_SLOT_MODES = {"auto", "explicit"}
_SLOT_STATUSES = {"streaming", "starting", "waiting", "error", "disabled"}
_DEVICE_KIND_ALIASES = {
    "physical": "physical",
    "usb": "physical",
    "integrated": "physical",
    "capture": "physical",
    "virtual": "virtual",
    "unknown": "unknown",
}
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_OPAQUE_DEVICE_ID = re.compile(r"^(?:sha256:)?[0-9a-fA-F]{16,64}$")
_URL = re.compile(r"(?i)\b(?:rtsp|rtsps|https?|file|camera|opencv)://[^\s]+")
_RAW_DEVICE_ID = re.compile(r"(?i)(?:@device_(?:pnp|sw|cm)_[^\s]+|(?:USB|PCI|SWD|ROOT)\\[^\s]+)")
_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(password|passwd|token|secret|authorization)\s*[:=]\s*[^\s,;]+"
)
_PID = re.compile(r"(?i)\bpid\s*[:=]\s*\d+")
_STDERR = re.compile(r"(?i)\bstderr\s*[:=].*$")


class HostCameraStatusReader:
    """Read and sanitize the untrusted, host-written camera bridge report.

    The report is deliberately status-only. No value from it is used to open a
    camera, construct a URL, or execute a process inside the backend container.
    """

    def __init__(
        self,
        path: Path,
        *,
        stale_seconds: float = 15.0,
        slot_rooms: Mapping[str, str] | None = None,
    ) -> None:
        self.path = Path(path)
        self.stale_seconds = float(stale_seconds)
        self.restrict_slots = slot_rooms is not None
        self.slot_rooms = {
            slot_id: _safe_text(room, 64) or slot_id
            for slot_id, room in (slot_rooms or {}).items()
            if _SAFE_ID.fullmatch(slot_id)
        }

    def read(self, *, now: datetime | None = None) -> dict[str, Any]:
        try:
            size = self.path.stat().st_size
        except FileNotFoundError:
            return _empty_report("not_reporting", "宿主机摄像头桥尚未报告状态")
        except OSError:
            return _empty_report("error", "无法读取宿主机摄像头桥状态")

        if size <= 0 or size > MAX_STATUS_BYTES:
            return _empty_report("error", "宿主机摄像头桥状态文件无效")

        try:
            raw = self.path.read_bytes()
            if len(raw) > MAX_STATUS_BYTES:
                return _empty_report("error", "宿主机摄像头桥状态文件过大")
            payload = json.loads(raw.decode("utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return _empty_report("error", "宿主机摄像头桥状态文件无效")

        if not isinstance(payload, dict) or type(payload.get("schema_version")) is not int:
            return _empty_report("error", "不支持的宿主机摄像头桥状态格式")
        if payload["schema_version"] != SCHEMA_VERSION:
            return _empty_report("error", "不支持的宿主机摄像头桥状态版本")

        reported_status = payload.get("status")
        if reported_status not in _REPORT_STATUSES:
            return _empty_report("error", "宿主机摄像头桥报告了无效状态")

        updated = _parse_timestamp(payload.get("updated_at"))
        if reported_status != "not_reporting" and updated is None:
            return _empty_report("error", "宿主机摄像头桥缺少有效更新时间")

        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        else:
            current = current.astimezone(timezone.utc)

        if updated is not None:
            age_seconds = (current - updated).total_seconds()
            if age_seconds < -max(60.0, self.stale_seconds):
                return _empty_report("error", "宿主机摄像头桥更新时间异常")
            stale = age_seconds > self.stale_seconds
        else:
            stale = False

        result: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "status": "stale" if stale else reported_status,
            "auto_discovery": payload.get("auto_discovery") is True,
            "updated_at": _format_timestamp(updated),
            "scan_interval_seconds": _safe_interval(payload.get("scan_interval_seconds")),
            "message": _safe_text(payload.get("message"), 240),
            "slots": self._sanitize_slots(payload.get("slots")),
            "devices": self._sanitize_devices(payload.get("devices")),
        }
        if stale:
            result["message"] = "宿主机摄像头桥状态已过期"
        return result

    def _sanitize_slots(self, raw_slots: Any) -> list[dict[str, Any]]:
        if not isinstance(raw_slots, list):
            return []
        slots: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw in raw_slots[:MAX_SLOTS]:
            if not isinstance(raw, dict):
                continue
            slot_id = _safe_identifier(raw.get("slot_id"))
            if slot_id is None or slot_id in seen:
                continue
            if self.restrict_slots and slot_id not in self.slot_rooms:
                continue
            mode = raw.get("mode")
            status = raw.get("status")
            if mode not in _SLOT_MODES or status not in _SLOT_STATUSES:
                continue
            seen.add(slot_id)
            item: dict[str, Any] = {
                "slot_id": slot_id,
                "room": self.slot_rooms.get(slot_id) or _safe_text(raw.get("room"), 64) or slot_id,
                "mode": mode,
                "status": status,
                "device_kind": _safe_device_kind(raw.get("device_kind")),
            }
            _copy_optional_text(item, "device_name", raw.get("device_name"), 128)
            device_id = _safe_device_id(raw.get("device_id"))
            if device_id is not None:
                item["device_id"] = device_id
            last_seen = _parse_timestamp(raw.get("last_seen_at"))
            if last_seen is not None:
                item["last_seen_at"] = _format_timestamp(last_seen)
            _copy_optional_text(item, "last_error", raw.get("last_error"), 180)
            slots.append(item)
        return slots

    def _sanitize_devices(self, raw_devices: Any) -> list[dict[str, Any]]:
        if not isinstance(raw_devices, list):
            return []
        devices: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw in raw_devices[:MAX_DEVICES]:
            if not isinstance(raw, dict):
                continue
            device_id = _safe_device_id(raw.get("id"))
            if device_id is None or device_id in seen:
                continue
            seen.add(device_id)
            item: dict[str, Any] = {
                "id": device_id,
                "name": _safe_text(raw.get("name"), 128) or "未命名摄像头",
                "kind": _safe_device_kind(raw.get("kind")),
                "eligible": raw.get("eligible") is True,
            }
            _copy_optional_text(item, "reason", raw.get("reason"), 160)
            assigned_slot = _safe_identifier(raw.get("assigned_slot"))
            if assigned_slot is not None and (not self.restrict_slots or assigned_slot in self.slot_rooms):
                item["assigned_slot"] = assigned_slot
            devices.append(item)
        return devices


def redact_sensitive_text(value: Any, max_length: int = 240) -> str:
    """Return a display-safe diagnostic without URLs, secrets, PnP IDs, or stderr."""

    return _safe_text(value, max_length) or ""


def _empty_report(status: str, message: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "auto_discovery": False,
        "updated_at": None,
        "scan_interval_seconds": None,
        "message": message,
        "slots": [],
        "devices": [],
    }


def _safe_text(value: Any, max_length: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = "".join(" " if character in "\r\n\t" else character for character in value)
    text = "".join(character for character in text if ord(character) >= 32 and ord(character) != 127)
    text = " ".join(text.split())
    text = _URL.sub("[已隐藏地址]", text)
    text = _RAW_DEVICE_ID.sub("[已隐藏设备标识]", text)
    text = _SECRET_ASSIGNMENT.sub(lambda match: f"{match.group(1)}=[已隐藏]", text)
    text = _PID.sub("pid=[已隐藏]", text)
    text = _STDERR.sub("stderr=[已隐藏]", text)
    text = text.strip()
    return text[:max_length] if text else None


def _safe_identifier(value: Any) -> str | None:
    if not isinstance(value, str) or not _SAFE_ID.fullmatch(value):
        return None
    return value


def _safe_device_id(value: Any) -> str | None:
    if not isinstance(value, str) or not _OPAQUE_DEVICE_ID.fullmatch(value):
        return None
    return value.lower()


def _safe_device_kind(value: Any) -> str:
    return _DEVICE_KIND_ALIASES.get(value, "unknown")


def _safe_interval(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    interval = float(value)
    if interval < 0.1 or interval > 3600.0:
        return None
    return interval


def _parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or len(value) > 64:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _format_timestamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _copy_optional_text(target: dict[str, Any], name: str, value: Any, max_length: int) -> None:
    cleaned = _safe_text(value, max_length)
    if cleaned is not None:
        target[name] = cleaned
