import cv2
import numpy as np
import pytest

from worker.source import frames


def test_file_is_every_nth_frame_in_order_then_ends(tmp_path):
    path = str(tmp_path / "clip.mp4")
    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 48))
    for i in range(10):
        out.write(np.full((48, 64, 3), i * 20, dtype=np.uint8))
    out.release()

    got = list(frames(path, stride=3))
    assert [round(f.media_time_s, 1) for f in got] == [0.0, 0.3, 0.6, 0.9]
    assert all(f.captured_at.tzinfo is not None for f in got)


def test_missing_file_fails_fast(tmp_path):
    with pytest.raises(SystemExit, match="cannot open"):
        next(frames(str(tmp_path / "nope.mp4"), stride=1))
