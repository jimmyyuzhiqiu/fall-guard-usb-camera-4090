from __future__ import annotations

import sys
import threading
import unittest
from pathlib import Path


BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from fall_guard_backend.inference import (  # noqa: E402
    BatchingInferenceEngine,
    CausalFrameBuffer,
    InferenceResult,
    MockInferenceEngine,
    TimedFrame,
)


class CausalFrameBufferTests(unittest.TestCase):
    def test_two_second_history_selects_sixteen_time_spaced_frames(self) -> None:
        buffer = CausalFrameBuffer()
        for index in range(17):
            timestamp = index / 8.0
            buffer.append(TimedFrame(timestamp, f"frame-{index}"))
        selected = buffer.select(2.0)
        self.assertIsNotNone(selected)
        self.assertEqual(len(selected), 16)
        self.assertEqual(selected[0].timestamp, 0.0)
        self.assertEqual(selected[-1].timestamp, 2.0)
        self.assertEqual(len({item.timestamp for item in selected}), 16)

    def test_last_sixteen_8fps_frames_are_not_mistaken_for_two_seconds(self) -> None:
        buffer = CausalFrameBuffer()
        for index in range(16):
            timestamp = index / 8.0
            buffer.append(TimedFrame(timestamp, index))
        self.assertIsNone(buffer.select(15 / 8.0))

    def test_large_source_gap_invalidates_window(self) -> None:
        buffer = CausalFrameBuffer(max_source_gap_seconds=0.30)
        for timestamp in [0.0, 0.125, 0.25, 0.375, 1.0, 1.125, 1.25, 1.5, 1.75, 2.0]:
            buffer.append(TimedFrame(timestamp, timestamp))
        self.assertIsNone(buffer.select(2.0))

    def test_mock_engine_is_dependency_free(self) -> None:
        result = MockInferenceEngine(score=0.91).score_batch([["frame"]])[0]
        self.assertEqual(result.fall_score, 0.91)
        self.assertEqual(result.top_label, "Standing")

    def test_batcher_coalesces_two_camera_threads(self) -> None:
        class RecordingEngine:
            name = "recording"

            def __init__(self) -> None:
                self.batch_sizes: list[int] = []

            def score_batch(self, videos):
                self.batch_sizes.append(len(videos))
                return [InferenceResult(float(index), "Standing", 1.0, 1.0) for index, _ in enumerate(videos)]

            def health(self):
                return {"name": self.name, "ready": True}

        underlying = RecordingEngine()
        engine = BatchingInferenceEngine(underlying, batch_wait_seconds=0.05)
        barrier = threading.Barrier(3)
        results: list[float] = []

        def call() -> None:
            barrier.wait()
            results.append(engine.score_batch([["frame"]])[0].fall_score)

        threads = [threading.Thread(target=call) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join(timeout=2.0)
        engine.close()
        self.assertEqual(underlying.batch_sizes, [2])
        self.assertEqual(sorted(results), [0.0, 1.0])


if __name__ == "__main__":
    unittest.main()
