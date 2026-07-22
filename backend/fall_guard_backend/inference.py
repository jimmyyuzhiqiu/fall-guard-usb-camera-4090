from __future__ import annotations

import bisect
import threading
import time
from collections import deque
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence


@dataclass(frozen=True, slots=True)
class TimedFrame:
    timestamp: float
    frame: Any
    captured_at: str = ""


class CausalFrameBuffer:
    """Timestamp-based trailing window matching the offline VideoMAE audit.

    At 8 FPS a two-second range contains about 17 samples. The model inputs are
    the nearest frames to 16 evenly spaced target timestamps, not merely the
    latest 16 frames (which would span only 1.875 seconds).
    """

    def __init__(
        self,
        *,
        window_seconds: float = 2.0,
        num_frames: int = 16,
        history_seconds: float = 3.0,
        max_sample_distance_seconds: float = 0.22,
        max_source_gap_seconds: float = 0.40,
        edge_tolerance_seconds: float = 0.10,
    ) -> None:
        if window_seconds <= 0 or num_frames < 2 or history_seconds < window_seconds:
            raise ValueError("invalid causal buffer configuration")
        self.window_seconds = float(window_seconds)
        self.num_frames = int(num_frames)
        self.history_seconds = float(history_seconds)
        self.max_sample_distance_seconds = float(max_sample_distance_seconds)
        self.max_source_gap_seconds = float(max_source_gap_seconds)
        self.edge_tolerance_seconds = float(edge_tolerance_seconds)
        self._frames: deque[TimedFrame] = deque()
        self._lock = threading.RLock()

    def append(self, frame: TimedFrame) -> None:
        with self._lock:
            if self._frames and frame.timestamp < self._frames[-1].timestamp:
                raise ValueError("frame timestamps must be monotonic")
            self._frames.append(frame)
            cutoff = frame.timestamp - self.history_seconds
            while self._frames and self._frames[0].timestamp < cutoff:
                self._frames.popleft()

    def clear(self) -> None:
        with self._lock:
            self._frames.clear()

    def select(self, end_timestamp: float | None = None) -> list[TimedFrame] | None:
        with self._lock:
            frames = list(self._frames)
        if not frames:
            return None
        end = float(frames[-1].timestamp if end_timestamp is None else end_timestamp)
        start = end - self.window_seconds
        timestamps = [item.timestamp for item in frames]
        if timestamps[0] > start + self.edge_tolerance_seconds:
            return None
        if timestamps[-1] < end - self.edge_tolerance_seconds:
            return None

        selected: list[TimedFrame] = []
        for index in range(self.num_frames):
            target = start + self.window_seconds * index / (self.num_frames - 1)
            position = bisect.bisect_left(timestamps, target)
            candidates = []
            if position < len(frames):
                candidates.append(frames[position])
            if position > 0:
                candidates.append(frames[position - 1])
            nearest = min(candidates, key=lambda item: abs(item.timestamp - target))
            if abs(nearest.timestamp - target) > self.max_sample_distance_seconds:
                return None
            selected.append(nearest)

        unique_times = sorted({item.timestamp for item in selected})
        if any(right - left > self.max_source_gap_seconds for left, right in zip(unique_times, unique_times[1:])):
            return None
        return selected

    def __len__(self) -> int:
        with self._lock:
            return len(self._frames)


@dataclass(frozen=True, slots=True)
class InferenceResult:
    fall_score: float
    top_label: str
    top_score: float
    latency_ms: float


class MockInferenceEngine:
    name = "mock"

    def __init__(self, score: float = 0.02) -> None:
        self.score = float(score)

    def score_batch(self, videos: Sequence[Sequence[Any]]) -> list[InferenceResult]:
        return [InferenceResult(self.score, "Standing", 1.0 - self.score, 0.0) for _ in videos]

    def health(self) -> dict[str, Any]:
        return {"name": self.name, "ready": True, "device": "cpu", "error": ""}


@dataclass(slots=True)
class _BatchRequest:
    videos: Sequence[Sequence[Any]]
    ready: threading.Event
    results: list[InferenceResult] | None = None
    error: BaseException | None = None


class BatchingInferenceEngine:
    """Coalesce synchronous camera calls into one underlying GPU batch."""

    def __init__(self, engine: Any, *, batch_wait_seconds: float = 0.03, max_batch_size: int = 8) -> None:
        self.engine = engine
        self.name = getattr(engine, "name", "batched")
        self.batch_wait_seconds = float(batch_wait_seconds)
        self.max_batch_size = int(max_batch_size)
        self._condition = threading.Condition()
        self._queue: deque[_BatchRequest] = deque()
        self._closed = False
        self._thread = threading.Thread(target=self._run, name="videomae-batcher", daemon=True)
        self._thread.start()

    def score_batch(self, videos: Sequence[Sequence[Any]]) -> list[InferenceResult]:
        if not videos:
            return []
        request = _BatchRequest(videos=videos, ready=threading.Event())
        with self._condition:
            if self._closed:
                raise RuntimeError("batching inference engine is closed")
            self._queue.append(request)
            self._condition.notify()
        request.ready.wait()
        if request.error is not None:
            raise request.error
        return request.results or []

    def health(self) -> dict[str, Any]:
        health = dict(self.engine.health())
        with self._condition:
            health["batch_queue_depth"] = len(self._queue)
            health["batch_wait_ms"] = round(self.batch_wait_seconds * 1000.0, 1)
        return health

    def close(self) -> None:
        with self._condition:
            self._closed = True
            while self._queue:
                request = self._queue.popleft()
                request.error = RuntimeError("batching inference engine closed")
                request.ready.set()
            self._condition.notify_all()
        self._thread.join(timeout=2.0)

    def _run(self) -> None:
        while True:
            with self._condition:
                while not self._queue and not self._closed:
                    self._condition.wait()
                if self._closed:
                    return
                deadline = time.monotonic() + self.batch_wait_seconds
                while not self._closed and time.monotonic() < deadline:
                    remaining = deadline - time.monotonic()
                    if remaining > 0:
                        self._condition.wait(timeout=remaining)
                requests: list[_BatchRequest] = []
                video_count = 0
                while self._queue:
                    candidate = self._queue[0]
                    if requests and video_count + len(candidate.videos) > self.max_batch_size:
                        break
                    requests.append(self._queue.popleft())
                    video_count += len(candidate.videos)
                    if video_count >= self.max_batch_size:
                        break
            flat = [video for request in requests for video in request.videos]
            try:
                results = self.engine.score_batch(flat)
                if len(results) != len(flat):
                    raise RuntimeError("underlying engine returned the wrong batch size")
                offset = 0
                for request in requests:
                    count = len(request.videos)
                    request.results = results[offset : offset + count]
                    offset += count
            except BaseException as exc:
                for request in requests:
                    request.error = exc
            finally:
                for request in requests:
                    request.ready.set()


class VideoMAEEngine:
    """Lazy-loaded local VideoMAE engine; importing this module needs no torch."""

    name = "videomae"

    def __init__(self, model_path: str | Path, device: str = "auto") -> None:
        self.model_path = Path(model_path)
        self.requested_device = device
        self._device = "unloaded"
        self._processor: Any = None
        self._model: Any = None
        self._torch: Any = None
        self._labels: list[str] = []
        self._fall_index = 0
        self._error = ""
        self._load_lock = threading.RLock()
        self._inference_lock = threading.Lock()

    def load(self) -> None:
        with self._load_lock:
            if self._model is not None:
                return
            try:
                import torch
                from transformers import VideoMAEForVideoClassification, VideoMAEImageProcessor

                if not (self.model_path / "config.json").is_file():
                    raise FileNotFoundError(f"VideoMAE config missing: {self.model_path}")
                if self.requested_device == "auto":
                    device = "cuda:0" if torch.cuda.is_available() else "cpu"
                else:
                    device = self.requested_device
                if device.startswith("cuda") and not torch.cuda.is_available():
                    raise RuntimeError("CUDA requested but torch.cuda.is_available() is false")
                processor = VideoMAEImageProcessor.from_pretrained(self.model_path, local_files_only=True)
                model = VideoMAEForVideoClassification.from_pretrained(
                    self.model_path,
                    local_files_only=True,
                ).eval().to(device)
                labels = [str(model.config.id2label[index]) for index in range(model.config.num_labels)]
                fall_index = next((index for index, label in enumerate(labels) if label.lower() == "falldown"), 0)
                self._torch = torch
                self._processor = processor
                self._model = model
                self._labels = labels
                self._fall_index = fall_index
                self._device = device
                self._error = ""
            except Exception as exc:
                self._error = f"{type(exc).__name__}: {exc}"
                raise

    def score_batch(self, videos: Sequence[Sequence[Any]]) -> list[InferenceResult]:
        if not videos:
            return []
        self.load()
        torch = self._torch
        started = time.perf_counter()
        rgb_videos = [[_bgr_to_rgb(frame) for frame in video] for video in videos]
        with self._inference_lock:
            inputs = self._processor(rgb_videos, return_tensors="pt")
            pixel_values = inputs["pixel_values"].to(self._device, non_blocking=True)
            amp = (
                torch.autocast(device_type="cuda", dtype=torch.float16)
                if self._device.startswith("cuda")
                else nullcontext()
            )
            with torch.inference_mode(), amp:
                logits = self._model(pixel_values=pixel_values).logits
            probabilities = logits.softmax(dim=-1).float().cpu().numpy()
        latency_ms = (time.perf_counter() - started) * 1000.0
        results: list[InferenceResult] = []
        for row in probabilities:
            top_index = int(row.argmax())
            results.append(
                InferenceResult(
                    fall_score=float(row[self._fall_index]),
                    top_label=self._labels[top_index],
                    top_score=float(row[top_index]),
                    latency_ms=latency_ms,
                )
            )
        return results

    def health(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "ready": self._model is not None,
            "device": self._device,
            "model_path": str(self.model_path),
            "error": self._error,
        }


def _bgr_to_rgb(frame: Any) -> Any:
    try:
        return frame[:, :, ::-1].copy()
    except (TypeError, AttributeError, IndexError) as exc:
        raise ValueError("VideoMAE frames must be HxWx3 array-like values") from exc
