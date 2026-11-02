from collections.abc import Sequence
from dataclasses import dataclass, field

from worker.breach import Point, Track, Zone, point_in_polygon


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

    def update(
        self, zones: Sequence[Zone], tracks: Sequence[Track], width: int, height: int, now: float
    ) -> list[Crowding]:
        alerts = []
        # Forget zones that are no longer watched, so one coming back starts its hold again.
        active = {z.id for z in zones}
        self._over_since = {k: v for k, v in self._over_since.items() if k in active}
        self._last_alert = {k: v for k, v in self._last_alert.items() if k in active}
        for zone in zones:
            capacity = self.capacities.get(zone.id)
            if capacity is None:
                continue
            people = [t for t in tracks if point_in_polygon(t.feet(width, height), zone.polygon)]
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
