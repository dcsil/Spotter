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
        self._first_step = True

    def step(self) -> None:
        state = self.drone.state()
        task = self.backend.heartbeat(state.telemetry if state else None)
        override = bool(state and state.telemetry.get("manual_override"))
        first, self._first_step = self._first_step, False

        if self.active and (task is None or task.id != self.active.task.id):
            if task is None:
                log.info("task %s cancelled: holding position", self.active.task.id)
                if not override:
                    self._safely(self.drone.abort)
            else:
                log.info("task %s replaced by %s", self.active.task.id, task.id)
            self.active = None

        if task is None:
            return
        if self.active is None:
            if first and task.status == "arrived":
                # We restarted while it was on station. Keep watching it; don't fly it again.
                self.active = Active(task, None, self.clock(), arrived=True)
            else:
                self._start(task, state, override)
            return
        if override:
            self._finish("failed", "The pilot took over on the controller")
        elif not self.active.arrived:
            self._check_arrival(state)

    def _start(self, task: Task, state: DroneState | None, override: bool) -> None:
        if state is None:
            return  # no link to the drone yet; the task waits
        if override:
            self._report(task, "rejected", "Manual override is on: clear it on the controller to accept tasks")
            return
        if reason := self._outside_limits(task, state.telemetry):
            self._report(task, "rejected", reason)
            return
        try:
            seq = self.drone.goto(
                task.latitude, task.longitude, task.altitude_m, task.heading_deg, self.limits.max_speed_mps
            )
            self.drone.gimbal_pitch(task.gimbal_pitch_deg)
        except CommandRejected as e:
            self._report(task, "rejected", f"Drone refused it: {e}")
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

    def _check_arrival(self, state: DroneState | None) -> None:
        active = self.active
        if state is not None and state.reached_seq is not None and state.reached_seq == active.seq:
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

    def _report(self, task: Task, status: str, detail: str | None = None) -> None:
        log.info("task %s: %s%s", task.id, status, f" ({detail})" if detail else "")
        self.backend.report(task.id, status, detail)

    def _finish(self, status: str, detail: str) -> None:
        self._report(self.active.task, status, detail)
        self.active = None

    def _safely(self, command: Callable[[], None]) -> None:
        try:
            command()
        except (CommandRejected, httpx.HTTPError) as e:
            log.warning("drone command failed: %s", e)
