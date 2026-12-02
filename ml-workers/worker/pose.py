"""Keeps the drone's latest pose from the Core API, so alerts can be placed on the ground.

Telemetry arrives about once a second and isn't matched to frames: right while the drone hovers, loose while it
flies or turns (LIMITATIONS.md).
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from worker.breach import Point
from worker.camera import Camera, Pose, to_frame, to_ground

log = logging.getLogger(__name__)
POLL_S = 1.0
# An older pose may no longer match the picture, so alerts go without a ground position instead.
STALE_AFTER_S = 3.0


@dataclass(frozen=True)
class Seen:
    pose: Pose
    hfov_deg: float

    def ground(self, point: Point, width: int, height: int) -> tuple[float, float] | None:
        """(latitude, longitude) seen at this frame point, or None at the horizon or too far out."""
        return to_ground(self.pose, Camera(self.hfov_deg, width / height), point)

    def to_frame(self, latitude: float, longitude: float, width: int, height: int) -> Point | None:
        """Frame point (fractions, may be outside 0..1) showing this ground spot, or None if it is behind the camera."""
        return to_frame(self.pose, Camera(self.hfov_deg, width / height), latitude, longitude)

    def geo_point(self, point: Point, width: int, height: int) -> dict | None:
        """Where this frame point is on the ground, as the detection's geo_point, or None."""
        ground = self.ground(point, width, height)
        if ground is None:
            return None
        return {"latitude": round(ground[0], 7), "longitude": round(ground[1], 7)}


class PoseFeed:
    """Polls GET /v1/worker/video-sessions/{id}/pose on a background thread."""

    def __init__(self, api: httpx.Client, video_session_id: str, clock: Callable[[], float] = time.monotonic) -> None:
        self.api, self.path, self.clock = api, f"/v1/worker/video-sessions/{video_session_id}/pose", clock
        self._seen: Seen | None = None
        self._at = float("-inf")
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._failing = False
        self._warned_no_fov = False

    def start(self) -> None:
        threading.Thread(target=self._run, name="pose", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def current(self) -> Seen | None:
        """The pose, if the drone reported it under STALE_AFTER_S ago (its age at the API, plus since we polled)."""
        with self._lock:
            return self._seen if self.clock() - self._at < STALE_AFTER_S else None

    def poll(self) -> None:
        body = self.api.get(self.path).raise_for_status().json()
        telemetry, hfov = body.get("telemetry"), body.get("camera_hfov_deg")
        pose = Pose.from_telemetry(telemetry) if telemetry else None
        age = body.get("age_s") or 0.0
        if pose and not hfov:
            # Otherwise alerts quietly go without a ground position; say why, once until it's fixed.
            if not self._warned_no_fov:
                log.warning(
                    "the drone reports its pose but its model has no field of view, so alerts go without a ground "
                    "position: set DRONE_MODEL on the adapter to a model in the API's CAMERA_HFOV_DEG"
                )
            self._warned_no_fov = True
        elif hfov:
            self._warned_no_fov = False
        with self._lock:
            self._seen = Seen(pose, hfov) if pose and hfov else None
            # When the drone reported, on our clock: the API's clock may differ from ours, the age doesn't.
            self._at = self.clock() - age

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.poll()
                if self._failing:
                    log.info("drone pose is back")
                self._failing = False
            except Exception as e:
                # Any odd reply, not just HTTP errors: the feed must outlive it. Logged once per outage.
                if not self._failing:
                    log.warning("can't read the drone pose (%s); alerts go without a ground position", e)
                self._failing = True
            self._stop.wait(POLL_S)
