"""Keeps the drone doing what the backend says, one heartbeat at a time, and never fights the pilot.

Each step: read the drone, heartbeat (telemetry out, the task it should be doing back), then reconcile.
- A new task: check it against the limits, send the goto and camera tilt, report accepted.
- On the way: report arrived when the drone says it reached that goto; failed on timeout.
- The task went away (cancelled): stop the drone where it is. Replaced by another: fly the new one.
- Manual override on the controller: report failed and send nothing more. The pilot has it.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from adapter.backend import Backend, Task
from adapter.drone import CommandRejected, Drone, DroneState
from adapter.geo import distance_m

log = logging.getLogger(__name__)

# WildBridge reports "reached" and the latest goto's seq separately, so for a moment after a new goto it can show
# the old target's reached with the new seq. Arrival also needs the drone to be there; looser than WildBridge's own
# 1.5 m and 0.5 m, so it never holds up a real arrival.
ARRIVAL_RADIUS_M = 5.0
ARRIVAL_ALTITUDE_M = 2.0


@dataclass(frozen=True)
class Limits:
    max_speed_mps: float = 5.0
    max_altitude_m: float = 120.0
    max_distance_from_home_m: float = 500.0
    arrival_timeout_s: float = 300.0


@dataclass
class Active:
    task: Task
    seq: int | None  # None for a task adopted after a restart, already arrived
    started_at: float
    arrived: bool = False


class Agent:
    def __init__(self, backend: Backend, drone: Drone, limits: Limits, clock: Callable[[], float] = time.monotonic):
        self.backend, self.drone, self.limits, self.clock = backend, drone, limits, clock
        self.active: Active | None = None
        # A flight to a task that's no longer the drone's: stop it, retrying until it's stopped, a new goto
        # replaces it, or the pilot takes over.
        self.stop_pending = False
        self._first_step = True

    def step(self) -> None:
        state = self.drone.state()
        task = self.backend.heartbeat(state.telemetry if state else None)
        override = bool(state and state.telemetry.get("manual_override"))
        # The first step with telemetry: before it, there's no telling whether an arrived task is still on station.
        first = self._first_step and state is not None
        if state is not None:
            self._first_step = False

        if self.active and (task is None or task.id != self.active.task.id):
            if task is None:
                log.info("task %s cancelled: holding position", self.active.task.id)
                self.stop_pending = True
            else:
                log.info("task %s replaced by %s", self.active.task.id, task.id)
                # The new task's goto replaces this flight, if it starts; otherwise it is stopped below.
                self.stop_pending = self.stop_pending or not self.active.arrived
            self.active = None

        starting = task is not None and self.active is None
        if starting:
            if first and task.status == "arrived" and state is not None and _at(task, state.telemetry):
                # We restarted while it was on station. Keep watching it; don't fly it again.
                self.active = Active(task, None, self.clock(), arrived=True)
            else:
                self._start(task, state, override)
        if self.stop_pending:
            self._stop_stale_flight(override)
        if task is None or starting:
            return
        if override:
            self._finish("failed", "The pilot took over on the controller")
        elif not self.active.arrived:
            self._check_arrival(state)

    def _start(self, task: Task, state: DroneState | None, override: bool) -> None:
        if state is None:
            return  # no link to the drone yet; the task waits
        if override:
            self._refuse(task, "Manual override is on: clear it on the controller to accept tasks")
            return
        if reason := self._outside_limits(task, state.telemetry):
            self._refuse(task, reason)
            return
        try:
            # Tilt first: if it fails, no flight has started that would need stopping.
            self.drone.gimbal_pitch(task.gimbal_pitch_deg)
            seq = self.drone.goto(
                task.latitude, task.longitude, task.altitude_m, task.heading_deg, self.limits.max_speed_mps
            )
        except CommandRejected as e:
            self._refuse(task, f"Drone refused it: {e}")
            return
        except httpx.HTTPError as e:
            self._report(task, "failed", f"Couldn't reach the drone: {e}")
            return
        # Already accepted (or further) means we're resuming it: re-send the goto, don't report backwards.
        if task.status != "pending" or self.backend.report(task.id, "accepted"):
            log.info("task %s: flying to %.6f,%.6f at %.0f m", task.id, task.latitude, task.longitude, task.altitude_m)
            self.active = Active(task, seq, self.clock())
        else:
            log.info("task %s was cancelled as it started: holding position", task.id)
            self._safely(self.drone.abort)

    def _stop_stale_flight(self, override: bool) -> None:
        if self.active is not None and self.active.seq is not None:
            self.stop_pending = False  # a new goto took over
        elif override:
            self.stop_pending = False  # the pilot has it
        elif self._safely(self.drone.abort):
            log.info("stopped the flight to a task that's no longer the drone's")
            self.stop_pending = False

    def _check_arrival(self, state: DroneState | None) -> None:
        active = self.active
        if (
            state is not None
            and state.reached_seq is not None
            and state.reached_seq == active.seq
            and _at(active.task, state.telemetry)
        ):
            # Again on arrival: the tilt sent at the start can be lost while the drone turns.
            self._safely(lambda: self.drone.gimbal_pitch(active.task.gimbal_pitch_deg))
            if self.backend.report(active.task.id, "arrived"):
                log.info("task %s: on station", active.task.id)
                active.arrived = True
            else:
                self.active = None
        elif self.clock() - active.started_at > self.limits.arrival_timeout_s:
            self._safely(self.drone.abort)
            self._finish("failed", f"Didn't arrive within {self.limits.arrival_timeout_s:.0f} s; holding position")

    def _outside_limits(self, task: Task, telemetry: dict) -> str | None:
        if task.altitude_m > self.limits.max_altitude_m:
            return f"Altitude {task.altitude_m:.0f} m is above this drone's limit of {self.limits.max_altitude_m:.0f} m"
        home = telemetry.get("home_latitude"), telemetry.get("home_longitude")
        if None in home:
            return "The drone has no home point yet"
        away = distance_m(*home, task.latitude, task.longitude)
        if away > self.limits.max_distance_from_home_m:
            return (
                f"{away:.0f} m from home is beyond this drone's limit of {self.limits.max_distance_from_home_m:.0f} m"
            )
        return None

    def _refuse(self, task: Task, detail: str) -> None:
        # Only a task that hasn't started can be rejected; one already accepted or arrived (we restarted, or it
        # came back mid-run) can only fail.
        self._report(task, "rejected" if task.status == "pending" else "failed", detail)

    def _report(self, task: Task, status: str, detail: str | None = None) -> None:
        log.info("task %s: %s%s", task.id, status, f" ({detail})" if detail else "")
        if not self.backend.report(task.id, status, detail):
            log.warning("backend refused %s for task %s", status, task.id)

    def _finish(self, status: str, detail: str) -> None:
        self._report(self.active.task, status, detail)
        self.active = None

    def _safely(self, command: Callable[[], None]) -> bool:
        try:
            command()
            return True
        except (CommandRejected, httpx.HTTPError) as e:
            log.warning("drone command failed: %s", e)
            return False


def _at(task: Task, telemetry: dict) -> bool:
    """The drone is at the task's position and height, as far as its telemetry says."""
    lat, lon, alt = telemetry.get("latitude"), telemetry.get("longitude"), telemetry.get("altitude_m")
    if lat is None or lon is None or alt is None:
        return False
    return (
        distance_m(lat, lon, task.latitude, task.longitude) <= ARRIVAL_RADIUS_M
        and abs(alt - task.altitude_m) <= ARRIVAL_ALTITUDE_M
    )
