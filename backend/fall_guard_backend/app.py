from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from .bridge_state import HostCameraStatusReader
from .config import Settings
from .schemas import FeedbackRequest, LoginRequest, NotificationTestRequest, ResolveRequest, SettingsUpdate
from .storage import Storage, utc_now


# Valid 1x1 JPEG used by MockRuntime and API smoke tests without OpenCV.
_MOCK_JPEG = base64.b64decode(
    b"/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////"
    b"2wBDAf//////////////////////////////////////////////////////////////////////////////////////"
    b"wAARCAABAAEDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAX/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIQAxAAAAEf/8QAFBAB"
    b"AAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABBQJ//8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAgBAwEBPwF//8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/a"
    b"AAgBAgEBPwF//8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQAGPwJ//8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPyF//9oADAMBAAIA"
    b"AwAAABAf/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAgBAwEBPxB//8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAgBAgEBPxB//8QAFBABAAAAAAAA"
    b"AAAAAAAAAAAAAP/aAAgBAQABPxB//9k="
)


class Runtime(Protocol):
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    def health(self) -> dict[str, Any]: ...
    def status(self) -> dict[str, Any]: ...
    def cameras(self) -> list[dict[str, Any]]: ...
    def restart_camera(self, camera_id: str) -> dict[str, Any] | None: ...
    def snapshot(self, camera_id: str) -> bytes | None: ...
    def update_settings(self) -> None: ...
    async def test_notification(self, channel: str) -> dict[str, Any]: ...


class MockRuntime:
    """API-compatible runtime replaced later by the camera/VideoMAE service."""

    def __init__(self, settings: Settings, storage: Storage) -> None:
        self.settings = settings
        self.storage = storage
        self.started_at = time.monotonic()
        self.running = False
        self._cameras: dict[str, dict[str, Any]] = {}
        for camera in settings.cameras:
            self._cameras[camera.id] = {
                "id": camera.id,
                "name": camera.name,
                "source_kind": camera.source_kind,
                "enabled": camera.enabled,
                "status": "starting" if camera.enabled else "disabled",
                "last_frame_at": None,
                "observed_fps": 0.0,
                "fall_score": 0.02,
                "model_state": "normal",
                "inference_latency_ms": 0.0,
                "last_error": "",
                "roi": {"x": 21.875, "y": 0.0, "width": 56.25, "height": 100.0, "unit": "percent"},
                "snapshot_url": f"/api/v1/cameras/{camera.id}/snapshot",
                "stream_url": f"/api/v1/cameras/{camera.id}/stream.mjpg",
            }

    async def start(self) -> None:
        self.running = True
        now = utc_now()
        for camera in self._cameras.values():
            if camera["enabled"]:
                camera.update(status="online", last_frame_at=now, observed_fps=15.0, inference_latency_ms=0.2)

    async def stop(self) -> None:
        self.running = False

    def health(self) -> dict[str, Any]:
        return {
            "status": "ok" if self.running else "starting",
            "runtime": "mock",
            "engine": {"name": "mock", "ready": self.running},
            "database": {"ready": True, "journal_mode": self.storage.journal_mode},
            "notifications": {"configured_channels": _configured_channels(self.settings)},
            "uptime_seconds": round(time.monotonic() - self.started_at, 3),
        }

    def status(self) -> dict[str, Any]:
        cameras = self.cameras()
        return {
            "system_status": "系统正常" if self.running else "正在启动",
            "alert_enabled": True,
            "model": {
                "name": "VideoMAE",
                "runtime": "mock",
                "threshold": self.settings.threshold,
                "confirm_span_seconds": self.settings.confirm_seconds,
                "ready": self.running,
            },
            "cameras_online": sum(item["status"] == "online" for item in cameras),
            "cameras_total": len(cameras),
            "unresolved_events": self.storage.event_count("open"),
            "notification_channels": _configured_channels(self.settings),
            "uptime_seconds": round(time.monotonic() - self.started_at, 3),
        }

    def cameras(self) -> list[dict[str, Any]]:
        return [dict(camera) for camera in self._cameras.values()]

    def restart_camera(self, camera_id: str) -> dict[str, Any] | None:
        camera = self._cameras.get(camera_id)
        if camera is None:
            return None
        camera.update(status="online", last_frame_at=utc_now(), last_error="")
        return dict(camera)

    def snapshot(self, camera_id: str) -> bytes | None:
        return _MOCK_JPEG if camera_id in self._cameras else None

    def update_settings(self) -> None:
        return None

    async def test_notification(self, channel: str) -> dict[str, Any]:
        self.storage.add_notification(channel=channel, status="sent")
        return {"ok": True, "channel": channel, "runtime": "mock", "sent_at": utc_now()}


class CookieSigner:
    def __init__(self, secret: str, lifetime_seconds: int) -> None:
        self.secret = secret.encode("utf-8")
        self.lifetime_seconds = lifetime_seconds

    def issue(self) -> str:
        payload = {
            "sub": "admin",
            "iat": int(time.time()),
            "exp": int(time.time()) + self.lifetime_seconds,
            "nonce": secrets.token_hex(8),
        }
        encoded = _urlsafe(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        signature = _urlsafe(hmac.new(self.secret, encoded.encode("ascii"), hashlib.sha256).digest())
        return f"{encoded}.{signature}"

    def verify(self, token: str | None) -> bool:
        if not token or "." not in token:
            return False
        encoded, supplied = token.rsplit(".", 1)
        expected = _urlsafe(hmac.new(self.secret, encoded.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(supplied, expected):
            return False
        try:
            payload = json.loads(_unurlsafe(encoded))
            return payload.get("sub") == "admin" and int(payload.get("exp", 0)) >= int(time.time())
        except (ValueError, TypeError, json.JSONDecodeError):
            return False


def _urlsafe(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _unurlsafe(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


class WebSocketHub:
    def __init__(self) -> None:
        self.connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.connections.discard(websocket)

    async def broadcast(self, event_type: str, data: dict[str, Any]) -> None:
        message = {"type": event_type, "at": utc_now(), "data": data}
        dead: list[WebSocket] = []
        for websocket in tuple(self.connections):
            try:
                await websocket.send_json(message)
            except Exception:
                dead.append(websocket)
        for websocket in dead:
            self.disconnect(websocket)


def _public_event(event: dict[str, Any]) -> dict[str, Any]:
    result = dict(event)
    event_id = str(result["id"])
    snapshot = result.pop("snapshot_path", None)
    roi_snapshot = result.pop("roi_snapshot_path", None)
    clip = result.pop("clip_path", None)
    result["snapshot_url"] = f"/api/v1/events/{event_id}/snapshot" if snapshot else None
    result["roi_snapshot_url"] = f"/api/v1/events/{event_id}/roi-snapshot" if roi_snapshot else None
    result["clip_url"] = f"/api/v1/events/{event_id}/clip" if clip else None
    return result


def create_app(settings: Settings | None = None, runtime: Runtime | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.ensure_directories()
    storage = Storage(settings.db_path)
    persisted = storage.load_settings()
    _apply_persisted_settings(settings, persisted)
    signer = CookieSigner(settings.secret_key, settings.session_hours * 3600)
    hub = WebSocketHub()
    bridge_status_path = settings.camera_bridge_status_path or settings.data_dir / "host-camera-status.json"
    host_camera_status = HostCameraStatusReader(
        bridge_status_path,
        stale_seconds=settings.camera_bridge_status_stale_seconds,
        slot_rooms={camera.id: camera.name for camera in settings.cameras},
    )
    if runtime is None:
        if settings.engine == "mock":
            runtime = MockRuntime(settings, storage)
        else:
            from .runtime import CameraRuntime

            runtime = CameraRuntime(settings, storage)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        loop = asyncio.get_running_loop()
        if hasattr(runtime, "set_event_callback"):
            runtime.set_event_callback(
                lambda event_type, data: asyncio.run_coroutine_threadsafe(
                    hub.broadcast(event_type, data), loop
                )
            )
        await runtime.start()
        yield
        await runtime.stop()
        storage.close()

    app = FastAPI(title="居家守护 API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.storage = storage
    app.state.runtime = runtime
    app.state.hub = hub
    app.state.host_camera_status = host_camera_status

    async def require_admin(request: Request) -> str:
        if settings.auth_disabled:
            return "development-admin"
        if not signer.verify(request.cookies.get(settings.cookie_name)):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="authentication required")
        return "admin"

    protected = [Depends(require_admin)]

    @app.get("/health")
    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        payload = runtime.health()
        warnings: list[str] = []
        if settings.engine == "mock":
            warnings.append("mock inference runtime is active")
        if not settings.auth_disabled and settings.admin_password == "change-me":
            warnings.append("default admin password is active")
        if settings.secret_key == "development-only-change-me":
            warnings.append("default session secret is active")
        payload["warnings"] = warnings
        return payload

    @app.post("/api/auth/login")
    async def login(payload: LoginRequest, response: Response) -> dict[str, Any]:
        if not hmac.compare_digest(payload.password, settings.admin_password):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid password")
        response.set_cookie(
            settings.cookie_name,
            signer.issue(),
            max_age=settings.session_hours * 3600,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="strict",
            path="/",
        )
        return {"authenticated": True, "user": "admin"}

    @app.post("/api/auth/logout")
    async def logout(response: Response) -> dict[str, bool]:
        response.delete_cookie(settings.cookie_name, path="/")
        return {"authenticated": False}

    @app.get("/api/auth/me", dependencies=protected)
    async def auth_me() -> dict[str, Any]:
        return {"authenticated": True, "user": "admin", "auth_disabled": settings.auth_disabled}

    @app.get("/api/status", dependencies=protected)
    @app.get("/api/v1/status", dependencies=protected)
    async def system_status() -> dict[str, Any]:
        return runtime.status()

    @app.get("/api/cameras", dependencies=protected)
    @app.get("/api/v1/cameras", dependencies=protected)
    async def cameras() -> dict[str, Any]:
        items = runtime.cameras()
        return {"items": items, "total": len(items)}

    @app.get("/api/host-cameras", dependencies=protected)
    @app.get("/api/v1/host-cameras", dependencies=protected)
    async def host_cameras() -> dict[str, Any]:
        return host_camera_status.read()

    @app.post("/api/cameras/{camera_id}/restart", dependencies=protected)
    @app.post("/api/v1/cameras/{camera_id}/restart", dependencies=protected)
    async def restart_camera(camera_id: str) -> dict[str, Any]:
        camera = runtime.restart_camera(camera_id)
        if camera is None:
            raise HTTPException(status_code=404, detail="camera not found")
        await hub.broadcast("camera.status", camera)
        return camera

    @app.get("/api/cameras/{camera_id}/snapshot", dependencies=protected)
    @app.get("/api/v1/cameras/{camera_id}/snapshot", dependencies=protected)
    async def camera_snapshot(camera_id: str) -> Response:
        payload = runtime.snapshot(camera_id)
        if payload is None:
            raise HTTPException(status_code=404, detail="camera or snapshot not found")
        return Response(content=payload, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/cameras/{camera_id}/stream.mjpg", dependencies=protected)
    @app.get("/api/v1/cameras/{camera_id}/stream.mjpg", dependencies=protected)
    async def camera_stream(camera_id: str) -> StreamingResponse:
        if runtime.snapshot(camera_id) is None:
            raise HTTPException(status_code=404, detail="camera not found")

        async def frames():
            while True:
                frame = runtime.snapshot(camera_id)
                if frame is None:
                    return
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
                # The USB bridge publishes at 15 FPS. A 10 FPS MJPEG preview
                # is smooth enough for checking the scene without duplicating
                # the full RTSP bitrate in every browser.
                await asyncio.sleep(0.1)

        return StreamingResponse(frames(), media_type="multipart/x-mixed-replace; boundary=frame")

    @app.get("/api/events", dependencies=protected)
    @app.get("/api/v1/events", dependencies=protected)
    async def list_events(
        limit: int = Query(100, ge=1, le=500),
        offset: int = Query(0, ge=0),
        event_status: str | None = Query(None, alias="status"),
    ) -> dict[str, Any]:
        items = [_public_event(item) for item in storage.list_events(limit=limit, offset=offset, status=event_status)]
        return {"items": items, "total": storage.event_count(event_status)}

    @app.get("/api/events/{event_id}", dependencies=protected)
    @app.get("/api/v1/events/{event_id}", dependencies=protected)
    async def event_detail(event_id: str) -> dict[str, Any]:
        event = storage.get_event(event_id, include_related=True)
        if event is None:
            raise HTTPException(status_code=404, detail="event not found")
        return _public_event(event)

    @app.post("/api/events/{event_id}/feedback", dependencies=protected)
    @app.post("/api/v1/events/{event_id}/feedback", dependencies=protected)
    async def event_feedback(event_id: str, payload: FeedbackRequest) -> dict[str, Any]:
        event = storage.set_feedback(event_id, payload.label, payload.note)
        if event is None:
            raise HTTPException(status_code=404, detail="event not found")
        public = _public_event(event)
        await hub.broadcast("event.feedback", public)
        return public

    @app.post("/api/events/{event_id}/resolve", dependencies=protected)
    @app.post("/api/v1/events/{event_id}/resolve", dependencies=protected)
    @app.post("/api/events/{event_id}/close", dependencies=protected)
    @app.post("/api/v1/events/{event_id}/close", dependencies=protected)
    async def resolve_event(event_id: str, payload: ResolveRequest | None = Body(default=None)) -> dict[str, Any]:
        event = storage.resolve_event(event_id, payload.note if payload else "")
        if event is None:
            raise HTTPException(status_code=404, detail="event not found")
        public = _public_event(event)
        await hub.broadcast("event.resolved", public)
        return public

    @app.get("/api/events/{event_id}/{media_kind}", dependencies=protected)
    @app.get("/api/v1/events/{event_id}/{media_kind}", dependencies=protected)
    async def event_media(event_id: str, media_kind: str) -> FileResponse:
        fields = {"snapshot": "snapshot_path", "roi-snapshot": "roi_snapshot_path", "clip": "clip_path"}
        field = fields.get(media_kind)
        if field is None:
            raise HTTPException(status_code=404, detail="media not found")
        event = storage.get_event(event_id)
        if event is None or not event.get(field):
            raise HTTPException(status_code=404, detail="media not ready")
        path = Path(str(event[field])).resolve()
        root = settings.evidence_dir.resolve()
        if root not in path.parents or not path.is_file():
            raise HTTPException(status_code=404, detail="media not found")
        return FileResponse(path, media_type="video/mp4" if media_kind == "clip" else "image/jpeg")

    @app.post("/api/notifications/test", dependencies=protected)
    @app.post("/api/v1/notifications/test", dependencies=protected)
    async def notification_test(payload: NotificationTestRequest | None = Body(default=None)) -> dict[str, Any]:
        return await runtime.test_notification(payload.channel if payload else "all")

    @app.get("/api/settings", dependencies=protected)
    @app.get("/api/v1/settings", dependencies=protected)
    async def get_settings() -> dict[str, Any]:
        return settings.public_dict()

    @app.put("/api/settings", dependencies=protected)
    @app.put("/api/v1/settings", dependencies=protected)
    async def put_settings(payload: SettingsUpdate) -> dict[str, Any]:
        values = payload.model_dump(exclude_none=True)
        mapping = {
            "confirm_span_seconds": "confirm_seconds",
            "merge_gap_seconds": "candidate_merge_gap_seconds",
            "cooldown_seconds": "event_cooldown_seconds",
        }
        persisted: dict[str, Any] = {}
        for key, value in values.items():
            attribute = mapping.get(key, key)
            setattr(settings, attribute, value)
            persisted[key] = value
        settings.validate()
        storage.save_settings(persisted)
        runtime.update_settings()
        result = settings.public_dict()
        await hub.broadcast("settings.updated", result)
        return result

    @app.websocket("/api/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        if not settings.auth_disabled and not signer.verify(websocket.cookies.get(settings.cookie_name)):
            await websocket.close(code=4401)
            return
        await hub.connect(websocket)
        await websocket.send_json({"type": "status", "at": utc_now(), "data": runtime.status()})
        try:
            while True:
                message = await websocket.receive_text()
                if message.strip().lower() == "ping":
                    await websocket.send_json({"type": "pong", "at": utc_now(), "data": {}})
        except WebSocketDisconnect:
            hub.disconnect(websocket)

    return app


def _apply_persisted_settings(settings: Settings, values: dict[str, Any]) -> None:
    mapping = {
        "confirm_span_seconds": "confirm_seconds",
        "merge_gap_seconds": "candidate_merge_gap_seconds",
        "cooldown_seconds": "event_cooldown_seconds",
    }
    allowed = {
        "threshold",
        "confirm_span_seconds",
        "merge_gap_seconds",
        "cooldown_seconds",
        "household_dedup_seconds",
        "pre_roll_seconds",
        "post_roll_seconds",
        "retention_days",
    }
    for key, value in values.items():
        if key in allowed:
            setattr(settings, mapping.get(key, key), value)
    settings.validate()


def _configured_channels(settings: Settings) -> list[str]:
    channels: list[str] = []
    if settings.bark_url and settings.bark_device_key:
        channels.append("bark")
    if settings.ntfy_url and settings.ntfy_topic:
        channels.append("ntfy")
    if settings.telegram_bot_token and settings.telegram_chat_id:
        channels.append("telegram")
    if settings.webhook_url:
        channels.append("webhook")
    return channels
