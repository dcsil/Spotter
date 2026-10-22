"""Time-segmented zones for eval clips (worker/zones/<clip>.json, pixel polygons)."""

import json
from pathlib import Path

from worker.breach import Zone


class ClipZones:
    def __init__(self, path: str, video_session_id: str) -> None:
        data = json.loads(Path(path).read_text())
        width, height = data["width"], data["height"]
        if width <= 0 or height <= 0:
            raise SystemExit(f"{path}: width and height must be positive")
        # (start_s, end_s, Zone); end_s None means through the end of the clip.
        self.segments: list[tuple[float, float | None, Zone]] = []
        for z in data["zones"]:
            polygon = [[x / width, y / height] for x, y in z["polygon_px"]]
            zone = Zone(f"{video_session_id}-{z['id']}", polygon)
            end = z.get("end_s")
            self.segments.append((float(z.get("start_s", 0.0)), None if end is None else float(end), zone))

    @property
    def zone_ids(self) -> set[str]:
        return {zone.id for _, _, zone in self.segments}

    def active_at(self, t_s: float) -> list[Zone]:
        """Zones whose half-open interval [start_s, end_s) contains t_s."""
        return [zone for start, end, zone in self.segments if start <= t_s and (end is None or t_s < end)]
