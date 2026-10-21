import logging
import os
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

import cv2
import numpy as np

log = logging.getLogger(__name__)

# UDP drops packets and corrupts frames.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")


@dataclass(frozen=True)
class Frame:
    image: np.ndarray
    captured_at: datetime
    media_time_s: float | None  # None for live streams


def frames(url: str, stride: int) -> Iterator[Frame]:
    """Files: every `stride`-th frame, in order, once, so eval is reproducible. Live: always the newest frame."""
    return _live_frames(url) if "://" in url else _file_frames(url, stride)


def _file_frames(path: str, stride: int) -> Iterator[Frame]:
    cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        raise SystemExit(f"cannot open {path}")
    fps = cap.get(cv2.CAP_PROP_FPS)
    if not fps > 0:  # also catches NaN
        fps = 30.0
    index = 0
    while cap.grab():
        if index % stride == 0:
            ok, image = cap.retrieve()
            if ok:
                yield Frame(image, datetime.now(UTC), index / fps)
        index += 1
    cap.release()


def _open_stream(url: str) -> cv2.VideoCapture:
    while True:
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        if cap.isOpened():
            log.info("opened %s", url)
            return cap
        log.warning("cannot open %s, retrying in 2 s", url)
        time.sleep(2)


def _live_frames(url: str) -> Iterator[Frame]:
    # A reader thread keeps only the latest frame, so slow inference skips frames instead of falling behind.
    latest: Frame | None = None
    ready = threading.Condition()

    def read() -> None:
        nonlocal latest
        while True:
            cap = _open_stream(url)
            while True:
                ok, image = cap.read()
                if not ok:
                    break
                with ready:
                    latest = Frame(image, datetime.now(UTC), None)
                    ready.notify()
            cap.release()
            log.warning("stream ended, reopening")
            time.sleep(0.5)

    def has_frame() -> bool:
        return latest is not None

    threading.Thread(target=read, name="frame-reader", daemon=True).start()
    while True:
        with ready:
            ready.wait_for(has_frame)
            frame, latest = latest, None
        yield frame
