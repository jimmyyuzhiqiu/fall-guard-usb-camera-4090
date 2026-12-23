from __future__ import annotations

import asyncio
import shutil
import subprocess
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .bridge_state import redact_sensitive_text
from .config import CameraConfig, Settings
from .episode import FallEpisodeTracker
from .inference import BatchingInferenceEngine, CausalFrameBuffer, MockInferenceEngine, TimedFrame, VideoMAEEngine
from .notifications import NotificationManager
from .storage import Storage, utc_now


EventCallback = Callable[[str, dict[str, Any]], None]


@dataclass(slots=True)
class JpegFrame:
    timestamp: float
    captured_at: str
    payload: bytes


@dataclass(slots=True)
class EvidenceSession:
    event_id: str
    deadline: float
    frames: list[JpegFrame] = field(default_factory=list)


class OpenCVSource:
    def __init__(self, camera: CameraConfig) -> None:
        self.camera = camera
        self.capture: Any = None
        self.cv2: Any = None
        self.frame_interval = 0.0
        self.next_frame_at = 0.0

    def open(self) -> None:
        import cv2

        self.cv2 = cv2
        source: int | str = self.camera.source
        lower = self.camera.source.lower()
        if lower.startswith(("opencv://", "camera://")):
            source = int(self.camera.source.split("://", 1)[1])
        elif lower.startswith("file://"):
            source = self.camera.source.split("://", 1)[1]
        self.capture = cv2.VideoCapture(source)
        self.capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not self.capture.isOpened():
            self.close()
            raise RuntimeError(f"cannot open configured {self.camera.source_kind} camera source")
        fps = float(self.capture.get(cv2.CAP_PROP_FPS) or 0.0)
        if self.camera.source_kind == "file" and fps > 0:
            self.frame_interval = 1.0 / fps
            self.next_frame_at = time.monotonic()

    def read(self) -> Any | None:
        if self.capture is None:
            return None
        if self.frame_interval:
            delay = self.next_frame_at - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self.next_frame_at = max(self.next_frame_at + self.frame_interval, time.monotonic())
        ok, frame = self.capture.read()
        if ok and frame is not None:
            return frame
        if self.camera.source_kind == "file" and self.camera.loop_file:
            self.capture.set(self.cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self.capture.read()
            return frame if ok else None
        return None

    def close(self) -> None:
        if self.capture is not None:
            self.capture.release()
        self.capture = None


class MockSource:
    def __init__(self, camera: CameraConfig) -> None:
        self.camera = camera
        self.counter = 0

    def open(self) -> None:
        return None

    def read(self) -> Any:
        import cv2
        import numpy as np

        time.sleep(1.0 / 15.0)
        frame = np.full((480, 640, 3), (22, 29, 34), dtype=np.uint8)
        self.counter += 1
        x = 60 + (self.counter % 360)
        cv2.rectangle(frame, (x, 150), (x + 80, 390), (70, 160, 100), 3)
        cv2.putText(frame, f"MOCK {self.camera.name}", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (240, 240, 240), 2)
        return frame

    def close(self) -> None:
        return None


class CameraWorker:
    def __init__(
        self,
        camera: CameraConfig,
        settings: Settings,
        storage: Storage,
        engine: Any,
        emit: EventCallback,
        executor: ThreadPoolExecutor,
    ) -> None:
        self.camera = camera
        self.settings = settings
        self.storage = storage
        self.engine = engine
        self.emit = emit
        self.executor = executor
        self.tracker = self._new_tracker()
        self.causal = CausalFrameBuffer(
            window_seconds=settings.window_seconds,
            num_frames=settings.num_frames,
            history_seconds=max(3.0, settings.window_seconds + 1.0),
        )
        self.prebuffer: deque[JpegFrame] = deque()
        self.score_history: deque[tuple[float, str, float]] = deque()
        self.display_score_history: deque[tuple[float, float]] = deque()
        self.session: EvidenceSession | None = None
        self.stop_event = threading.Event()
        self.restart_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.lock = threading.RLock()
        self.latest_frame: Any = None
        self.latest_jpeg: bytes | None = None
        self.runtime: dict[str, Any] = {
            "id": camera.id,
            "name": camera.name,
            "source_kind": camera.source_kind,
            "enabled": camera.enabled,
            "status": "starting" if camera.enabled else "disabled",
            "last_frame_at": None,
            "observed_fps": 0.0,
            "fall_score": 0.0,
            "model_state": "normal",
            "inference_latency_ms": 0.0,
            "last_error": "",
            "roi": {"x": 0.0, "y": 0.0, "width": 100.0, "height": 100.0, "unit": "percent"},
            "snapshot_url": f"/api/v1/cameras/{camera.id}/snapshot",
            "stream_url": f"/api/v1/cameras/{camera.id}/stream.mjpg",
        }

    def _new_tracker(self) -> FallEpisodeTracker:
        return FallEpisodeTracker(
            threshold=self.settings.threshold,
            confirm_span_seconds=self.settings.confirm_seconds,
            merge_gap_seconds=self.settings.candidate_merge_gap_seconds,
            cooldown_seconds=self.settings.event_cooldown_seconds,
        )

    def start(self) -> None:
        if not self.camera.enabled or (self.thread and self.thread.is_alive()):
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, name=f"camera-{self.camera.id}", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=3.0)

    def restart(self) -> None:
        self._set(status="starting", last_error="")
        self.restart_event.set()

    def update_settings(self) -> None:
        with self.lock:
            self.tracker = self._new_tracker()

    def snapshot(self) -> bytes | None:
        with self.lock:
            return self.latest_jpeg

    def public(self) -> dict[str, Any]:
        with self.lock:
            payload = dict(self.runtime)
            payload["timeline"] = self._timeline_locked(time.monotonic())
            return payload

    def _timeline_locked(self, now: float, *, duration_seconds: float = 360.0, segments: int = 42) -> list[str]:
        """Aggregate recent inference scores into the dashboard's six-minute strip."""
        bucket_seconds = duration_seconds / segments
        maxima: list[float | None] = [None] * segments
        for captured_at, score in self.display_score_history:
            age = now - captured_at
            if age < 0.0 or age > duration_seconds:
                continue
            index = min(segments - 1, int((duration_seconds - age) / bucket_seconds))
            previous = maxima[index]
            maxima[index] = score if previous is None else max(previous, score)
        return [
            "gap" if score is None else "warning" if score >= self.settings.threshold else "normal"
            for score in maxima
        ]

    def _run(self) -> None:
        while not self.stop_event.is_set():
            source = MockSource(self.camera) if self.camera.source_kind == "mock" else OpenCVSource(self.camera)
            failure = ""
            report_offline = False
            try:
                self._set(status="starting", last_error="")
                source.open()
                self._read_loop(source)
            except Exception as exc:
                failure = redact_sensitive_text(f"{type(exc).__name__}: {exc}", 240)
                if not failure:
                    failure = f"{type(exc).__name__}: camera source failed"
                report_offline = True
            finally:
                try:
                    source.close()
                except Exception:
                    pass
                self._mark_disconnected(failure)
            if report_offline:
                self.emit("camera.offline", self.public())
            if not self.stop_event.wait(2.0):
                continue

    def _read_loop(self, source: Any) -> None:
        sample_interval = 1.0 / self.settings.sample_fps
        next_sample = 0.0
        next_inference = 0.0
        next_evidence = 0.0
        frame_counter = 0
        fps_started = time.monotonic()
        failures = 0
        while not self.stop_event.is_set() and not self.restart_event.is_set():
            frame = source.read()
            now = time.monotonic()
            if frame is None:
                failures += 1
                if failures >= 5:
                    raise RuntimeError("source returned no frames")
                time.sleep(0.05)
                continue
            failures = 0
            captured_at = utc_now()
            frame_counter += 1
            if now - fps_started >= 1.0:
                self._set(observed_fps=round(frame_counter / (now - fps_started), 2))
                frame_counter = 0
                fps_started = now
            jpeg = _encode_jpeg(frame, quality=78)
            height, width = frame.shape[:2]
            roi = _roi_percent(width, height)
            with self.lock:
                self.latest_frame = frame.copy()
                self.latest_jpeg = jpeg
                self.runtime.update(status="online", last_frame_at=captured_at, roi=roi, last_error="")

            if now >= next_sample:
                self.causal.append(TimedFrame(now, frame.copy(), captured_at))
                next_sample = now + sample_interval
            if now >= next_evidence:
                evidence = JpegFrame(now, captured_at, jpeg)
                self.prebuffer.append(evidence)
                cutoff = now - self.settings.pre_roll_seconds
                while self.prebuffer and self.prebuffer[0].timestamp < cutoff:
                    self.prebuffer.popleft()
                if self.session and (not self.session.frames or self.session.frames[-1].timestamp != now):
                    self.session.frames.append(evidence)
                next_evidence = now + 0.25

            if now >= next_inference:
                selected = self.causal.select(now)
                if selected is not None:
                    result = self.engine.score_batch([[item.frame for item in selected]])[0]
                    decision = self.tracker.update(now, result.fall_score)
                    self._set(
                        fall_score=round(result.fall_score, 6),
                        model_state=decision.state,
                        inference_latency_ms=round(result.latency_ms, 2),
                    )
                    self.score_history.append((now, captured_at, result.fall_score))
                    while self.score_history and self.score_history[0][0] < now - self.settings.pre_roll_seconds:
                        self.score_history.popleft()
                    with self.lock:
                        self.display_score_history.append((now, result.fall_score))
                        while self.display_score_history and self.display_score_history[0][0] < now - 360.0:
                            self.display_score_history.popleft()
                    if self.session:
                        self.storage.add_scores(self.session.event_id, [(captured_at, result.fall_score)])
                    if decision.alarm:
                        self._start_event(now, frame, decision.episode_start or now, decision.max_score)
                next_inference = now + self.settings.stride_seconds

            if self.session and now >= self.session.deadline:
                session = self.session
                self.session = None
                self.executor.submit(self._finalize_clip, session)
        self.restart_event.clear()

    def _mark_disconnected(self, error: str = "") -> None:
        session: EvidenceSession | None
        with self.lock:
            session = self.session
            self.session = None
            self.latest_frame = None
            self.latest_jpeg = None
            self.prebuffer.clear()
            self.score_history.clear()
            self.display_score_history.clear()
            self.runtime.update(
                status="offline" if self.camera.enabled else "disabled",
                observed_fps=0.0,
                fall_score=0.0,
                model_state="normal",
                inference_latency_ms=0.0,
                last_error=error,
            )
        self.causal.clear()
        self.tracker.reset(preserve_cooldown=True)
        if session is not None:
            self.executor.submit(self._finalize_clip, session)

    def _start_event(self, now: float, frame: Any, episode_start: float, max_score: float) -> None:
        if self.session is not None:
            self.emit(
                "fall.deduplicated",
                {"camera_id": self.camera.id, "event_id": self.session.event_id, "reason": "evidence session active"},
            )
            return
        event_id = __import__("uuid").uuid4().hex
        event_dir = self.settings.evidence_dir / datetime.now().strftime("%Y-%m-%d") / event_id
        event_dir.mkdir(parents=True, exist_ok=True)
        snapshot_path = event_dir / "snapshot.jpg"
        roi_path = event_dir / "model_roi.jpg"
        _write_jpeg(snapshot_path, frame)
        _write_jpeg(roi_path, _center_square(frame))
        alerted_at = datetime.now(timezone.utc)
        started_at = alerted_at - timedelta(seconds=max(0.0, now - episode_start))
        event = self.storage.create_event(
            event_id=event_id,
            camera_id=self.camera.id,
            camera_name=self.camera.name,
            started_at=started_at.isoformat(timespec="milliseconds"),
            alerted_at=alerted_at.isoformat(timespec="milliseconds"),
            max_score=max_score,
            snapshot_path=str(snapshot_path),
            roi_snapshot_path=str(roi_path),
        )
        self.storage.add_scores(event_id, [(captured_at, score) for _, captured_at, score in self.score_history])
        self.session = EvidenceSession(
            event_id=event_id,
            deadline=now + self.settings.post_roll_seconds,
            frames=list(self.prebuffer),
        )
        self.emit("fall.alert", _event_public(event, self.settings.public_base_url))

    def _finalize_clip(self, session: EvidenceSession) -> None:
        event = self.storage.get_event(session.event_id)
        if event is None:
            return
        snapshot_path = Path(str(event["snapshot_path"]))
        clip_path = snapshot_path.parent / "event.mp4"
        try:
            encoding, warning = _write_mp4(clip_path, session.frames, fps=4.0)
            self.storage.set_clip(session.event_id, str(clip_path), "ready")
            if warning:
                self._set(last_error=f"clip encoder fallback: {warning}")
            self.emit(
                "clip.ready",
                {
                    "event_id": session.event_id,
                    "clip_url": f"/api/v1/events/{session.event_id}/clip",
                    "encoding": encoding,
                    "warning": warning,
                },
            )
        except Exception as exc:
            self.storage.set_clip(session.event_id, None, "failed")
            self.emit("clip.failed", {"event_id": session.event_id, "error": f"{type(exc).__name__}: {exc}"})

    def _set(self, **values: Any) -> None:
        with self.lock:
            self.runtime.update(values)


class CameraRuntime:
    def __init__(self, settings: Settings, storage: Storage) -> None:
        self.settings = settings
        self.storage = storage
        self.started_at = time.monotonic()
        self.running = False
        self.maintenance_stop = threading.Event()
        self.maintenance_thread: threading.Thread | None = None
        self._callback: EventCallback = lambda _type, _data: None
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="evidence")
        self.notifications = NotificationManager(settings, storage)
        if settings.engine == "videomae" or (settings.engine == "auto" and (settings.model_path / "config.json").is_file()):
            base_engine: Any = VideoMAEEngine(settings.model_path)
        else:
            base_engine = MockInferenceEngine()
        self.engine = BatchingInferenceEngine(base_engine, batch_wait_seconds=0.03, max_batch_size=8)
        self.workers = {
            camera.id: CameraWorker(camera, settings, storage, self.engine, self._emit, self.executor)
            for camera in settings.cameras
        }

    def set_event_callback(self, callback: EventCallback) -> None:
        self._callback = callback

    def _emit(self, event_type: str, data: dict[str, Any]) -> None:
        if event_type == "fall.alert":
            self.notifications.send_event(data)
        self._callback(event_type, data)

    async def start(self) -> None:
        self.running = True
        self._cleanup_expired()
        self.maintenance_stop.clear()
        self.maintenance_thread = threading.Thread(target=self._maintenance_loop, name="retention-cleanup", daemon=True)
        self.maintenance_thread.start()
        for worker in self.workers.values():
            worker.start()

    async def stop(self) -> None:
        self.running = False
        self.maintenance_stop.set()
        if self.maintenance_thread:
            self.maintenance_thread.join(timeout=2.0)
        for worker in self.workers.values():
            worker.stop()
        self.engine.close()
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.notifications.close()

    def health(self) -> dict[str, Any]:
        cameras = self.cameras()
        return {
            "status": "ok" if self.running and all(item["status"] != "offline" for item in cameras) else "degraded",
            "runtime": "camera",
            "engine": self.engine.health(),
            "database": {"ready": True, "journal_mode": self.storage.journal_mode},
            "notifications": {"configured_channels": self.notifications.configured_channels()},
            "uptime_seconds": round(time.monotonic() - self.started_at, 3),
        }

    def status(self) -> dict[str, Any]:
        cameras = self.cameras()
        online = sum(item["status"] == "online" for item in cameras)
        engine_health = self.engine.health()
        return {
            "system_status": "系统正常" if online == len(cameras) and self.running else "系统异常",
            "alert_enabled": True,
            "model": {
                "name": "VideoMAE",
                "runtime": engine_health["name"],
                "threshold": self.settings.threshold,
                "confirm_span_seconds": self.settings.confirm_seconds,
                "ready": engine_health["ready"],
            },
            "cameras_online": online,
            "cameras_total": len(cameras),
            "unresolved_events": self.storage.event_count("open"),
            "notification_channels": self.notifications.configured_channels(),
            "uptime_seconds": round(time.monotonic() - self.started_at, 3),
        }

    def cameras(self) -> list[dict[str, Any]]:
        return [worker.public() for worker in self.workers.values()]

    def restart_camera(self, camera_id: str) -> dict[str, Any] | None:
        worker = self.workers.get(camera_id)
        if worker is None:
            return None
        worker.restart()
        return worker.public()

    def snapshot(self, camera_id: str) -> bytes | None:
        worker = self.workers.get(camera_id)
        return worker.snapshot() if worker else None

    def update_settings(self) -> None:
        for worker in self.workers.values():
            worker.update_settings()

    async def test_notification(self, channel: str) -> dict[str, Any]:
        return await asyncio.to_thread(self.notifications.test, channel)

    def _maintenance_loop(self) -> None:
        while not self.maintenance_stop.wait(3600.0):
            self._cleanup_expired()

    def _cleanup_expired(self) -> None:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=self.settings.retention_days)).isoformat(timespec="milliseconds")
        expired = self.storage.events_before(cutoff)
        root = self.settings.evidence_dir.resolve()
        removed: list[str] = []
        for event in expired:
            directories: set[Path] = set()
            for field in ("snapshot_path", "roi_snapshot_path", "clip_path"):
                raw = event.get(field)
                if not raw:
                    continue
                path = Path(str(raw)).resolve()
                if root not in path.parents:
                    continue
                directories.add(path.parent)
            for directory in directories:
                if root in directory.parents and directory.name == str(event["id"]):
                    shutil.rmtree(directory, ignore_errors=True)
            removed.append(str(event["id"]))
        if removed:
            self.storage.delete_events(removed)
            self._emit("retention.cleaned", {"event_count": len(removed), "cutoff": cutoff})


def _encode_jpeg(frame: Any, quality: int = 80) -> bytes:
    import cv2

    ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return encoded.tobytes()


def _write_jpeg(path: Path, frame: Any) -> None:
    path.write_bytes(_encode_jpeg(frame, quality=88))


def _center_square(frame: Any) -> Any:
    height, width = frame.shape[:2]
    size = min(width, height)
    x = (width - size) // 2
    y = (height - size) // 2
    return frame[y : y + size, x : x + size]


def _roi_percent(width: int, height: int) -> dict[str, float | str]:
    size = min(width, height)
    return {
        "x": round((width - size) * 50.0 / width, 4),
        "y": round((height - size) * 50.0 / height, 4),
        "width": round(size * 100.0 / width, 4),
        "height": round(size * 100.0 / height, 4),
        "unit": "percent",
    }


def _write_mp4(path: Path, frames: list[JpegFrame], fps: float) -> tuple[str, str]:
    import cv2
    import numpy as np

    if not frames:
        raise RuntimeError("no evidence frames")
    first = cv2.imdecode(np.frombuffer(frames[0].payload, dtype=np.uint8), cv2.IMREAD_COLOR)
    if first is None:
        raise RuntimeError("cannot decode evidence JPEG")
    height, width = first.shape[:2]
    temporary = path.with_name(path.stem + ".tmp.mp4")
    ffmpeg = shutil.which("ffmpeg")
    ffmpeg_error = ""
    if ffmpeg:
        command = [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            f"{width}x{height}",
            "-r",
            str(float(fps)),
            "-i",
            "pipe:0",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(temporary),
        ]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            assert process.stdin is not None
            for item in frames:
                frame = cv2.imdecode(np.frombuffer(item.payload, dtype=np.uint8), cv2.IMREAD_COLOR)
                if frame is None:
                    continue
                if frame.shape[1] != width or frame.shape[0] != height:
                    frame = cv2.resize(frame, (width, height))
                process.stdin.write(frame.tobytes())
            process.stdin.close()
            if process.stderr:
                stderr = process.stderr.read().decode("utf-8", errors="replace")
                process.stderr.close()
            else:
                stderr = ""
            return_code = process.wait(timeout=120)
            if return_code == 0 and temporary.is_file() and temporary.stat().st_size > 0:
                temporary.replace(path)
                return "h264/yuv420p", ""
            ffmpeg_error = stderr.strip() or f"ffmpeg exited {return_code}"
        except Exception as exc:
            process.kill()
            process.wait(timeout=5)
            ffmpeg_error = f"{type(exc).__name__}: {exc}"
        finally:
            temporary.unlink(missing_ok=True)

    writer = cv2.VideoWriter(str(temporary), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    if not writer.isOpened():
        raise RuntimeError("MP4 writer could not open")
    try:
        for item in frames:
            frame = cv2.imdecode(np.frombuffer(item.payload, dtype=np.uint8), cv2.IMREAD_COLOR)
            if frame is None:
                continue
            if frame.shape[1] != width or frame.shape[0] != height:
                frame = cv2.resize(frame, (width, height))
            writer.write(frame)
    finally:
        writer.release()
    temporary.replace(path)
    return "mp4v", ffmpeg_error or "ffmpeg executable not found"


def _event_public(event: dict[str, Any], public_base_url: str = "") -> dict[str, Any]:
    event_id = str(event["id"])
    detail_path = f"/events/{event_id}"
    detail_url = f"{public_base_url.rstrip('/')}{detail_path}" if public_base_url else detail_path
    return {
        "id": event_id,
        "camera_id": event["camera_id"],
        "camera_name": event["camera_name"],
        "started_at": event["started_at"],
        "alerted_at": event["alerted_at"],
        "status": event["status"],
        "max_score": event["max_score"],
        "snapshot_url": f"/api/v1/events/{event_id}/snapshot",
        "roi_snapshot_url": f"/api/v1/events/{event_id}/roi-snapshot",
        "clip_url": None,
        "clip_status": event["clip_status"],
        "detail_url": detail_url,
        "review_url": detail_url,
    }
