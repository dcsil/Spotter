import logging
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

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
    polygon: list[list[float]] | None  # fractions of frame size; None for a zone drawn only on the map
    geo_polygon: list[tuple[float, float]] | None = None  # (latitude, longitude) corners on the ground
    revision: int = 1

    @classmethod
    def from_api(cls, z: dict) -> "Zone":
        """From one zone of the worker assignment."""
        geo = z.get("geo_polygon")
        return cls(
            z["id"],
            z.get("polygon"),
            [(p["latitude"], p["longitude"]) for p in geo] if geo else None,
            z.get("revision", 1),
        )

    def contains(self, feet: Point, seen, width: int, height: int) -> bool | None:
        """Whether these feet (frame fractions) are in the zone, or None if the zone can't be watched right now.

        With a fresh drone pose (`seen`) and a ground outline, the feet are placed on the ground and tested there:
        the zone stays where it was drawn when the drone moves. Otherwise the frame outline is used, which is
        all a replayed clip has. A person at or above the horizon has no place on the ground, so is outside.
        """
        if self.geo_polygon and seen is not None:
            ground = seen.ground(feet, width, height)
            if ground is None:
                return False
            # x is longitude and y is latitude, so the same polygon test works on the ground.
            return point_in_polygon((ground[1], ground[0]), [(lon, lat) for lat, lon in self.geo_polygon])
        if self.polygon:
            return point_in_polygon(feet, self.polygon)
        return None


class UnwatchedZones:
    """Says once, per zone, that it can't be watched without a drone pose, and again if that happens anew."""

    def __init__(self) -> None:
        self._said: set[str] = set()

    def skipped(self, zone: Zone) -> None:
        if zone.id not in self._said:
            self._said.add(zone.id)
            log.warning(
                "zone %s has no outline on the video frame and the drone has no fresh pose: not watching", zone.id
            )

    def watched(self, zone: Zone) -> None:
        self._said.discard(zone.id)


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
    # Someone clipping the edge of a zone is inside for a fraction of a second; an entry lasts longer.
    hold_s: float = 0.4
    # The tracker drops a person for a frame or two now and then; that should not restart the hold.
    gap_s: float = 0.2
    # Shorter than the API's 60 s fold window, so a person who stays in the zone stays one incident.
    cooldown_s: float = 30.0
    _since: dict[tuple[str, int], float] = field(default_factory=dict, init=False)
    _last_seen: dict[tuple[str, int], float] = field(default_factory=dict, init=False)
    _frames: dict[tuple[str, int], int] = field(default_factory=dict, init=False)
    _last_alert: dict[tuple[str, int], float] = field(default_factory=dict, init=False)

    _unwatched: UnwatchedZones = field(default_factory=UnwatchedZones, init=False)

    def forget(self, zone_ids: Collection[str]) -> None:
        """Drop everything remembered about these zones, because they were edited or removed."""
        for table in (self._since, self._last_seen, self._frames, self._last_alert):
            for key in [k for k in table if k[0] in zone_ids]:
                del table[key]

    def update(self, tracks: Sequence[Track], width: int, height: int, now: float, seen=None) -> list[Breach]:
        """`seen` is the drone's fresh pose, if it has one: zones with a ground outline are tested on the ground."""
        breaches: list[Breach] = []
        for key in [k for k, t in self._last_seen.items() if now - t > self.gap_s]:
            del self._since[key], self._last_seen[key], self._frames[key]
        for track in tracks:
            feet = track.feet(width, height)
            for zone in self.zones:
                inside = zone.contains(feet, seen, width, height)
                if inside is None:
                    self._unwatched.skipped(zone)
                    continue
                self._unwatched.watched(zone)
                if not inside:
                    continue
                key = (zone.id, track.id)
                self._since.setdefault(key, now)
                self._last_seen[key] = now
                self._frames[key] = self._frames.get(key, 0) + 1
                last = self._last_alert.get(key)
                held = self._frames[key] >= self.required_frames and now - self._since[key] >= self.hold_s
                if held and (last is None or now - last >= self.cooldown_s):
                    self._last_alert[key] = now
                    breaches.append(Breach(zone, track))
        self._last_alert = {k: t for k, t in self._last_alert.items() if now - t < self.cooldown_s}
        return breaches
