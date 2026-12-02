from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from worker.breach import Point, Track, UnwatchedZones, Zone


@dataclass(frozen=True)
class Crowding:
    zone: Zone
    capacity: int
    people: list[Track]

    def centre(self, width: int, height: int) -> Point:
        feet = [t.feet(width, height) for t in self.people]
        return (sum(x for x, _ in feet) / len(feet), sum(y for _, y in feet) / len(feet))


@dataclass
class CrowdRule:
    """Alerts when a zone with a capacity stays over it, then re-sends so the incident shows the latest count."""

    capacities: dict[str, int]
    hold_s: float = 3.0
    resend_s: float = 30.0
    _over_since: dict[str, float] = field(default_factory=dict, init=False)
    _last_alert: dict[str, float] = field(default_factory=dict, init=False)
    _unwatched: UnwatchedZones = field(default_factory=UnwatchedZones, init=False)

    def forget(self, zone_ids: Collection[str]) -> None:
        """Drop everything remembered about these zones, because they were edited or removed."""
        for zone_id in zone_ids:
            self._over_since.pop(zone_id, None)
            self._last_alert.pop(zone_id, None)

    def update(
        self, zones: Sequence[Zone], tracks: Sequence[Track], width: int, height: int, now: float, seen=None
    ) -> list[Crowding]:
        """`seen` is the drone's fresh pose, if it has one: zones with a ground outline count people on the ground."""
        alerts = []
        # Forget zones that are no longer watched, so one coming back starts its hold again.
        active = {z.id for z in zones}
        self._over_since = {k: v for k, v in self._over_since.items() if k in active}
        self._last_alert = {k: v for k, v in self._last_alert.items() if k in active}
        for zone in zones:
            capacity = self.capacities.get(zone.id)
            if capacity is None:
                continue
            people = []
            for t in tracks:
                inside = zone.contains(t.feet(width, height), seen, width, height)
                if inside is None:
                    self._unwatched.skipped(zone)
                    people = []
                    break
                self._unwatched.watched(zone)
                if inside:
                    people.append(t)
            if len(people) <= capacity:
                self._over_since.pop(zone.id, None)
                self._last_alert.pop(zone.id, None)
                continue
            since = self._over_since.setdefault(zone.id, now)
            last = self._last_alert.get(zone.id)
            if now - since >= self.hold_s and (last is None or now - last >= self.resend_s):
                self._last_alert[zone.id] = now
                alerts.append(Crowding(zone, capacity, people))
        return alerts
