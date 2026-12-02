"""Keeps the session's zones up to date, so a zone a supervisor draws or edits is watched without a restart."""

import logging
import threading
from dataclasses import dataclass

import httpx

from worker.breach import Zone

log = logging.getLogger(__name__)
POLL_S = 2.0


@dataclass(frozen=True)
class ZoneSet:
    zones: list[Zone]
    # Zones with a capacity are for crowding; the rest are for breaches.
    capacities: dict[str, int]

    @classmethod
    def from_assignment(cls, assignment: dict) -> "ZoneSet":
        return cls(
            [Zone.from_api(z) for z in assignment["zones"]],
            {z["id"]: z["capacity"] for z in assignment["zones"] if z.get("capacity") is not None},
        )

    @property
    def revisions(self) -> dict[str, int]:
        """Each zone's revision, which goes up whenever its outline, type or capacity changes."""
        return {z.id: z.revision for z in self.zones}


def apply_zones(previous: ZoneSet, latest: ZoneSet, breach_rule, crowd_rule) -> set[str]:
    """Point the rules at the latest zones and make them forget the zones that changed. Returns those zone ids."""
    before, after = previous.revisions, latest.revisions
    changed = {i for i in before.keys() | after.keys() if before.get(i) != after.get(i)}
    # A capacity can only change with a revision, but check it anyway: stale rule state is worse than a reset.
    changed |= {i for i in after if previous.capacities.get(i) != latest.capacities.get(i)}
    if not changed:
        return changed
    breach_rule.forget(changed)
    crowd_rule.forget(changed)
    crowd_rule.capacities = latest.capacities
    # A zone with a capacity is for crowding; one breach per person in a crowd would bury that alert.
    breach_rule.zones = [z for z in latest.zones if z.id not in latest.capacities]
    return changed


class ZoneFeed:
    """Polls GET /v1/worker/video-sessions/{id} on a background thread and keeps the latest zones."""

    def __init__(self, api: httpx.Client, video_session_id: str, first: ZoneSet) -> None:
        self.api, self.path = api, f"/v1/worker/video-sessions/{video_session_id}"
        self._current = first
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._failing = False

    def start(self) -> None:
        threading.Thread(target=self._run, name="zones", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def current(self) -> ZoneSet:
        with self._lock:
            return self._current

    def poll(self) -> None:
        latest = ZoneSet.from_assignment(self.api.get(self.path).raise_for_status().json())
        with self._lock:
            self._current = latest

    def _run(self) -> None:
        while not self._stop.wait(POLL_S):
            try:
                self.poll()
                if self._failing:
                    log.info("zones are updating again")
                self._failing = False
            except Exception as e:
                # The last zones keep being watched. Logged once per outage.
                if not self._failing:
                    log.warning("can't refresh the zones (%s); watching the last ones", e)
                self._failing = True
