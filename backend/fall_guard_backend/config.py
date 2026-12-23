from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping


def _bool(value: str | bool | None, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _number(env: Mapping[str, str], name: str, default: float) -> float:
    value = env.get(name)
    return default if value in {None, ""} else float(value)


@dataclass(slots=True)
class CameraConfig:
    id: str
    name: str
    source: str
    enabled: bool = True
    loop_file: bool = True

    @property
    def source_kind(self) -> str:
        source = self.source.lower()
        if source.startswith("mock://"):
            return "mock"
        if source.startswith(("rtsp://", "rtsps://")):
            return "rtsp"
        if source.startswith(("opencv://", "camera://")):
            return "opencv"
        return "file"


def _default_cameras() -> list[CameraConfig]:
    return [
        CameraConfig("living-room", "客厅", "mock://living-room"),
        CameraConfig("study", "书房", "mock://study"),
    ]


def _parse_cameras(raw: str | None) -> list[CameraConfig]:
    if not raw:
        return _default_cameras()
    payload = json.loads(raw)
    if not isinstance(payload, list):
        raise ValueError("FALL_GUARD_CAMERAS_JSON must be a JSON array")
    cameras: list[CameraConfig] = []
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("Each camera entry must be an object")
        cameras.append(
            CameraConfig(
                id=str(item["id"]),
                name=str(item.get("name") or item["id"]),
                source=str(item.get("source") or item.get("url") or ""),
                enabled=_bool(item.get("enabled"), True),
                loop_file=_bool(item.get("loop_file"), True),
            )
        )
        if not cameras[-1].source:
            raise ValueError(f"Camera {cameras[-1].id!r} requires source or url")
    if len({camera.id for camera in cameras}) != len(cameras):
        raise ValueError("Camera ids must be unique")
    return cameras


@dataclass(slots=True)
class Settings:
    host: str = "0.0.0.0"
    port: int = 8000
    data_dir: Path = Path(".runtime/fall_guard")
    model_path: Path = Path("/models/videomae_fall7")
    engine: str = "mock"
    threshold: float = 0.90
    confirm_seconds: float = 1.0
    candidate_merge_gap_seconds: float = 1.0
    event_cooldown_seconds: float = 30.0
    household_dedup_seconds: float = 30.0
    pre_roll_seconds: float = 15.0
    post_roll_seconds: float = 30.0
    retention_days: int = 30
    sample_fps: float = 8.0
    window_seconds: float = 2.0
    num_frames: int = 16
    stride_seconds: float = 0.5
    cameras: list[CameraConfig] = field(default_factory=_default_cameras)
    auth_disabled: bool = False
    admin_password: str = "change-me"
    secret_key: str = "development-only-change-me"
    cookie_secure: bool = False
    cookie_name: str = "fall_guard_session"
    session_hours: int = 24
    ntfy_url: str = ""
    ntfy_topic: str = ""
    ntfy_token: str = ""
    bark_url: str = ""
    bark_device_key: str = ""
    bark_username: str = ""
    bark_password: str = ""
    bark_level: str = "timeSensitive"
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    webhook_url: str = ""
    public_base_url: str = ""
    camera_bridge_status_path: Path | None = None
    camera_bridge_status_stale_seconds: float = 15.0

    def __post_init__(self) -> None:
        if self.camera_bridge_status_path is None:
            self.camera_bridge_status_path = self.data_dir / "host-camera-status.json"
        else:
            self.camera_bridge_status_path = Path(self.camera_bridge_status_path)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "fall_guard.sqlite3"

    @property
    def evidence_dir(self) -> Path:
        return self.data_dir / "events"

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.evidence_dir.mkdir(parents=True, exist_ok=True)

    def public_dict(self) -> dict[str, Any]:
        return {
            "threshold": self.threshold,
            "confirm_span_seconds": self.confirm_seconds,
            "merge_gap_seconds": self.candidate_merge_gap_seconds,
            "cooldown_seconds": self.event_cooldown_seconds,
            "household_dedup_seconds": self.household_dedup_seconds,
            "pre_roll_seconds": self.pre_roll_seconds,
            "post_roll_seconds": self.post_roll_seconds,
            "retention_days": self.retention_days,
            "sample_fps": self.sample_fps,
            "window_seconds": self.window_seconds,
            "num_frames": self.num_frames,
            "stride_seconds": self.stride_seconds,
            "engine": self.engine,
            "public_base_url": self.public_base_url,
        }

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        source = os.environ if env is None else env
        data_dir = Path(source.get("FALL_GUARD_DATA_DIR", "/data"))
        bridge_status_path = source.get("FALL_GUARD_CAMERA_BRIDGE_STATUS_PATH", "").strip()
        settings = cls(
            host=source.get("FALL_GUARD_HOST", "0.0.0.0"),
            port=int(source.get("FALL_GUARD_PORT", "8000")),
            data_dir=data_dir,
            model_path=Path(source.get("FALL_GUARD_MODEL_PATH", "/models/videomae_fall7")),
            engine=source.get("FALL_GUARD_ENGINE", "mock").strip().lower(),
            threshold=_number(source, "FALL_GUARD_THRESHOLD", 0.90),
            confirm_seconds=_number(source, "FALL_GUARD_CONFIRM_SECONDS", 1.0),
            candidate_merge_gap_seconds=_number(source, "FALL_GUARD_CANDIDATE_MERGE_GAP_SECONDS", 1.0),
            event_cooldown_seconds=_number(source, "FALL_GUARD_EVENT_COOLDOWN_SECONDS", 30.0),
            household_dedup_seconds=_number(source, "FALL_GUARD_HOUSEHOLD_DEDUP_SECONDS", 30.0),
            pre_roll_seconds=_number(source, "FALL_GUARD_PRE_ROLL_SECONDS", 15.0),
            post_roll_seconds=_number(source, "FALL_GUARD_POST_ROLL_SECONDS", 30.0),
            retention_days=int(source.get("FALL_GUARD_RETENTION_DAYS", "30")),
            sample_fps=_number(source, "FALL_GUARD_SAMPLE_FPS", 8.0),
            window_seconds=_number(source, "FALL_GUARD_WINDOW_SECONDS", 2.0),
            num_frames=int(source.get("FALL_GUARD_NUM_FRAMES", "16")),
            stride_seconds=_number(source, "FALL_GUARD_STRIDE_SECONDS", 0.5),
            cameras=_parse_cameras(source.get("FALL_GUARD_CAMERAS_JSON")),
            auth_disabled=_bool(source.get("FALL_GUARD_DISABLE_AUTH"), False),
            admin_password=source.get("FALL_GUARD_ADMIN_PASSWORD", "change-me"),
            secret_key=source.get("FALL_GUARD_SECRET_KEY", "development-only-change-me"),
            cookie_secure=_bool(source.get("FALL_GUARD_COOKIE_SECURE"), False),
            cookie_name=source.get("FALL_GUARD_COOKIE_NAME", "fall_guard_session"),
            session_hours=int(source.get("FALL_GUARD_SESSION_HOURS", "24")),
            ntfy_url=source.get("FALL_GUARD_NTFY_URL", ""),
            ntfy_topic=source.get("FALL_GUARD_NTFY_TOPIC", ""),
            ntfy_token=source.get("FALL_GUARD_NTFY_TOKEN", ""),
            bark_url=source.get("FALL_GUARD_BARK_URL", ""),
            bark_device_key=source.get("FALL_GUARD_BARK_DEVICE_KEY", ""),
            bark_username=source.get("FALL_GUARD_BARK_USERNAME", ""),
            bark_password=source.get("FALL_GUARD_BARK_PASSWORD", ""),
            bark_level=source.get("FALL_GUARD_BARK_LEVEL", "timeSensitive"),
            telegram_bot_token=source.get("FALL_GUARD_TELEGRAM_BOT_TOKEN", ""),
            telegram_chat_id=source.get("FALL_GUARD_TELEGRAM_CHAT_ID", ""),
            webhook_url=source.get("FALL_GUARD_WEBHOOK_URL", ""),
            public_base_url=source.get("FALL_GUARD_PUBLIC_BASE_URL", "").rstrip("/"),
            camera_bridge_status_path=(
                Path(bridge_status_path) if bridge_status_path else data_dir / "host-camera-status.json"
            ),
            camera_bridge_status_stale_seconds=_number(
                source,
                "FALL_GUARD_CAMERA_BRIDGE_STATUS_STALE_SECONDS",
                15.0,
            ),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if not 0.0 <= self.threshold <= 1.0:
            raise ValueError("threshold must be between 0 and 1")
        for name in (
            "confirm_seconds",
            "candidate_merge_gap_seconds",
            "event_cooldown_seconds",
            "pre_roll_seconds",
            "post_roll_seconds",
            "sample_fps",
            "window_seconds",
            "stride_seconds",
            "camera_bridge_status_stale_seconds",
        ):
            if float(getattr(self, name)) <= 0:
                raise ValueError(f"{name} must be positive")
        if self.num_frames < 2 or self.retention_days < 1:
            raise ValueError("num_frames must be >=2 and retention_days >=1")
        if self.engine not in {"mock", "videomae", "auto"}:
            raise ValueError("engine must be mock, videomae or auto")
        if self.bark_level not in {"active", "timeSensitive", "passive", "critical"}:
            raise ValueError("bark_level must be active, timeSensitive, passive or critical")
