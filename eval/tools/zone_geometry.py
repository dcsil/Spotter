"""Time-aware zone geometry (interval model, schema_version 1)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

INF = math.inf


def load_clip_config(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected JSON object")
    return data


def segment_bounds(zone: dict[str, Any], clip_duration: float | None = None) -> tuple[float, float]:
    start = float(zone.get("start_s", 0.0))
    end_raw = zone.get("end_s")
    if end_raw is None:
        end = clip_duration if clip_duration is not None else INF
    else:
        end = float(end_raw)
    return start, end


def is_active_at(zone: dict[str, Any], t_s: float, clip_duration: float | None = None) -> bool:
    start, end = segment_bounds(zone, clip_duration)
    return start <= t_s < end


def active_zones_at(
    config: dict[str, Any],
    t_s: float,
    clip_duration: float | None = None,
) -> list[dict[str, Any]]:
    """Zones whose interval contains t_s (half-open [start_s, end_s))."""
    out: list[dict[str, Any]] = []
    for zone in config.get("zones") or []:
        if not zone.get("polygon_px"):
            continue
        if is_active_at(zone, t_s, clip_duration):
            out.append(zone)
    return out


def known_zone_ids(config: dict[str, Any]) -> set[str]:
    return {z["id"] for z in config.get("zones") or [] if z.get("id")}


def polygon_px_to_fractions(polygon_px: list[list[int]], width: int, height: int) -> list[list[float]]:
    if width <= 0 or height <= 0:
        raise ValueError("width and height must be positive")
    return [[x / width, y / height] for x, y in polygon_px]


def validate_zone_config(config: dict[str, Any], clip_duration: float | None = None) -> list[str]:
    errors: list[str] = []
    by_id: dict[str, list[tuple[float, float]]] = {}
    for i, zone in enumerate(config.get("zones") or []):
        zid = zone.get("id")
        if not zid:
            errors.append(f"zones[{i}]: missing id")
            continue
        poly = zone.get("polygon_px") or []
        if len(poly) < 3:
            errors.append(f"{zid}: polygon_px needs >= 3 points")
        start, end = segment_bounds(zone, clip_duration)
        if end <= start:
            errors.append(f"{zid}: end_s must be > start_s ({start} .. {end})")
        by_id.setdefault(zid, []).append((start, end))

    for zid, intervals in by_id.items():
        intervals.sort()
        for (a0, a1), (b0, b1) in zip(intervals, intervals[1:]):
            if b0 < a1:
                errors.append(f"{zid}: overlapping intervals [{a0},{a1}) and [{b0},{b1})")
    return errors


def zone_active_throughout_breach(
    config: dict[str, Any],
    zone_id: str,
    breach_start: float,
    breach_end: float,
    clip_duration: float | None = None,
) -> bool:
    """True if zone_id has geometry active at start, mid, and end of the breach window."""
    samples = [breach_start, (breach_start + breach_end) / 2, breach_end - 1e-3]
    for t in samples:
        active_ids = {z["id"] for z in active_zones_at(config, t, clip_duration)}
        if zone_id not in active_ids:
            return False
    return True
