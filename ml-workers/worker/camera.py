"""Where a point in the drone's video is on the ground, and back, from the drone's pose.

Assumes flat ground at the takeoff point's height (DJI altitude is above takeoff) and a lens with no distortion.
Works in metres east and north of the drone, which is accurate to well under a metre at the ranges we watch.
Frame points are fractions of the frame, (0, 0) top-left, like the zones.
"""

import math
from dataclasses import dataclass

from worker.breach import Point

EARTH_RADIUS_M = 6_371_008.8
# Rays that meet the ground further out than this are too flat to place anyone; it also keeps out the horizon.
MAX_RANGE_M = 1000.0

LatLon = tuple[float, float]


@dataclass(frozen=True)
class Pose:
    latitude: float
    longitude: float
    altitude_m: float  # above takeoff
    yaw_deg: float  # compass bearing the camera faces: 0 north, 90 east
    pitch_deg: float  # 0 level, -90 straight down

    @classmethod
    def from_telemetry(cls, t: dict) -> "Pose | None":
        """From the adapter's telemetry, or None if it lacks what we need.

        DJI reports gimbal yaw as a compass bearing, not relative to the nose, so it wins over the heading.
        """
        yaw = t.get("gimbal_yaw_deg")
        if yaw is None:
            yaw = t.get("heading_deg")
        needed = (t.get("latitude"), t.get("longitude"), t.get("altitude_m"), t.get("gimbal_pitch_deg"), yaw)
        if any(v is None for v in needed):
            return None
        return cls(t["latitude"], t["longitude"], t["altitude_m"], yaw % 360, t["gimbal_pitch_deg"])


@dataclass(frozen=True)
class Camera:
    hfov_deg: float  # horizontal field of view of the video
    aspect: float  # frame width / height

    @property
    def _half_w(self) -> float:
        return math.tan(math.radians(self.hfov_deg) / 2)


def _axes(pose: Pose) -> tuple[tuple[float, float, float], ...]:
    """Forward, right and image-down as east/north/up unit vectors."""
    yaw, pitch = math.radians(pose.yaw_deg), math.radians(pose.pitch_deg)
    sy, cy, sp, cp = math.sin(yaw), math.cos(yaw), math.sin(pitch), math.cos(pitch)
    forward = (sy * cp, cy * cp, sp)
    right = (cy, -sy, 0.0)
    down = (sy * sp, cy * sp, -cp)
    return forward, right, down


def to_ground(pose: Pose, camera: Camera, point: Point) -> LatLon | None:
    """(lat, lon) seen at this frame point, or None at or above the horizon, or too far out."""
    if pose.altitude_m <= 0:
        return None
    forward, right, down = _axes(pose)
    a = (point[0] - 0.5) * 2 * camera._half_w
    b = (point[1] - 0.5) * 2 * camera._half_w / camera.aspect
    ray = [f + a * r + b * d for f, r, d in zip(forward, right, down, strict=True)]
    if ray[2] >= 0:
        return None
    t = pose.altitude_m / -ray[2]
    east, north = t * ray[0], t * ray[1]
    if math.hypot(east, north) > MAX_RANGE_M:
        return None
    return _offset(pose.latitude, pose.longitude, east, north)


def to_frame(pose: Pose, camera: Camera, lat: float, lon: float) -> Point | None:
    """Frame point showing this ground spot, or None if it's behind the camera. May fall outside 0..1."""
    east, north = _metres(pose.latitude, pose.longitude, lat, lon)
    g = (east, north, -pose.altitude_m)
    forward, right, down = _axes(pose)
    depth = _dot(g, forward)
    if depth <= 1e-9:
        return None
    a, b = _dot(g, right) / depth, _dot(g, down) / depth
    return 0.5 + a / (2 * camera._half_w), 0.5 + b * camera.aspect / (2 * camera._half_w)


def _dot(u, v) -> float:
    return sum(x * y for x, y in zip(u, v, strict=True))


def _offset(lat: float, lon: float, east: float, north: float) -> LatLon:
    dlat = math.degrees(north / EARTH_RADIUS_M)
    dlon = math.degrees(east / (EARTH_RADIUS_M * math.cos(math.radians(lat))))
    return lat + dlat, lon + dlon


def _metres(lat0: float, lon0: float, lat: float, lon: float) -> tuple[float, float]:
    north = math.radians(lat - lat0) * EARTH_RADIUS_M
    east = math.radians(lon - lon0) * EARTH_RADIUS_M * math.cos(math.radians(lat0))
    return east, north
