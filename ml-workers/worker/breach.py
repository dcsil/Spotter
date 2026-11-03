from collections.abc import Sequence
from dataclasses import dataclass, field

Point = tuple[float, float]
# Boxes are clipped to the frame, and the polygon test treats the far edges as outside.
JUST_INSIDE = 1 - 1e-6


def point_in_polygon(p: Point, polygon: Sequence[Sequence[float]]) -> bool:
    x, y = p
    inside = False
    n = len(polygon)
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


@dataclass(frozen=True)
class Zone:
    id: str
    polygon: list[list[float]]  # fractions of frame size


@dataclass(frozen=True)
class Track:
    id: int
    box: tuple[float, float, float, float]  # x1, y1, x2, y2 px
    confidence: float

    def feet(self, width: int, height: int) -> Point:
        """Bottom-centre of the box, normalised: where the person stands."""
        x1, _, x2, y2 = self.box
        return (min((x1 + x2) / 2 / width, JUST_INSIDE), min(y2 / height, JUST_INSIDE))


@dataclass(frozen=True)
class Breach:
    zone: Zone
    track: Track


@dataclass
class BreachRule:
    zones: list[Zone]
    required_frames: int = 3
    # Shorter than the API's 60 s fold window, so a person who stays in the zone stays one incident.
    cooldown_s: float = 30.0
    _streak: dict[tuple[str, int], int] = field(default_factory=dict, init=False)
    _last_alert: dict[tuple[str, int], float] = field(default_factory=dict, init=False)

    def update(self, tracks: Sequence[Track], width: int, height: int, now: float) -> list[Breach]:
        breaches: list[Breach] = []
        seen: set[tuple[str, int]] = set()
        for track in tracks:
            feet = track.feet(width, height)
            for zone in self.zones:
                if not point_in_polygon(feet, zone.polygon):
                    continue
                key = (zone.id, track.id)
                seen.add(key)
                self._streak[key] = self._streak.get(key, 0) + 1
                last = self._last_alert.get(key)
                if self._streak[key] >= self.required_frames and (last is None or now - last >= self.cooldown_s):
                    self._last_alert[key] = now
                    breaches.append(Breach(zone, track))
        self._streak = {k: v for k, v in self._streak.items() if k in seen}
        self._last_alert = {k: t for k, t in self._last_alert.items() if now - t < self.cooldown_s}
        return breaches
