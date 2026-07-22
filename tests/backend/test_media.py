from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

try:
    import cv2  # noqa: F401
    import numpy as np

    from fall_guard_backend.runtime import JpegFrame, _encode_jpeg, _write_mp4

    MEDIA_AVAILABLE = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
except ImportError:
    MEDIA_AVAILABLE = False


@unittest.skipUnless(MEDIA_AVAILABLE, "ffmpeg, ffprobe, OpenCV and numpy are required")
class MediaTests(unittest.TestCase):
    def test_event_mp4_is_browser_compatible_h264_yuv420p(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "event.mp4"
            frames = []
            for index in range(8):
                image = np.full((120, 160, 3), (index * 20, 40, 80), dtype=np.uint8)
                frames.append(JpegFrame(index / 4.0, f"t{index}", _encode_jpeg(image)))
            encoding, warning = _write_mp4(path, frames, fps=4.0)
            self.assertEqual(encoding, "h264/yuv420p")
            self.assertEqual(warning, "")
            probe = subprocess.run(
                [
                    shutil.which("ffprobe"),
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=codec_name,pix_fmt",
                    "-of",
                    "csv=p=0",
                    str(path),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertEqual(probe.stdout.strip(), "h264,yuv420p")


if __name__ == "__main__":
    unittest.main()
