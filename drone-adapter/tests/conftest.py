import dataclasses
import time
from typing import ClassVar

import pytest

from adapter.backend import Task
from adapter.sim import SimDrone, Simulator
from adapter.wildbridge import WildBridge

HOME = (43.6629, -79.3957)


def wait_for(condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


def task(task_id="t1", north_m=100.0, east_m=0.0, **fields) -> Task:
    """A task this far from home. 1e-5 deg latitude is about 1.11 m."""
    values = {
        "id": task_id,
        "status": "pending",
        "latitude": HOME[0] + north_m / 111_195,
        "longitude": HOME[1] + east_m / (111_195 * 0.7234),
        "altitude_m": 30.0,
        "heading_deg": 90.0,
        "gimbal_pitch_deg": -90.0,
    }
    return Task(**(values | fields))


class FakeBackend:
    """The Core API's agent routes in memory, with the same status rules: anything else gets a 409 (False)."""

    TRANSITIONS: ClassVar = {
        "pending": {"accepted", "rejected", "failed"},
        "accepted": {"arrived", "failed"},
        "arrived": {"failed"},
    }

    def __init__(self):
        self.task: Task | None = None
        self.cancelled: set[str] = set()
        self.reports: list[tuple[str, str, str | None]] = []
        # Reports the real backend would answer 409; an adapter that sends one is out of step with it.
        self.refused: list[tuple[str, str]] = []
        self.telemetry: list[dict | None] = []

    def heartbeat(self, telemetry):
        self.telemetry.append(telemetry)
        return self.task

    def report(self, task_id, status, detail=None):
        if task_id in self.cancelled or self.task is None or self.task.id != task_id:
            return False
        if status != self.task.status and status not in self.TRANSITIONS.get(self.task.status, set()):
            self.refused.append((self.task.status, status))
            return False
        self.reports.append((task_id, status, detail))
        self.task = dataclasses.replace(self.task, status=status)
        if status in ("rejected", "failed"):
            self.task = None
        return True

    def cancel(self):
        self.cancelled.add(self.task.id)
        self.task = None

    def statuses(self):
        return [s for _, s, _ in self.reports]


@pytest.fixture
def sim():
    s = Simulator(SimDrone(*HOME), http_port=0, telemetry_port=0, speedup=50, telemetry_hz=50).start()
    yield s
    s.stop()


@pytest.fixture
def wildbridge(sim):
    wb = WildBridge("127.0.0.1", sim.http_port, sim.telemetry_port)
    wb.start_telemetry()
    assert wait_for(lambda: wb.state() is not None)
    yield wb
    wb.stop()


@pytest.fixture
def backend():
    b = FakeBackend()
    yield b
    assert b.refused == [], "the adapter sent a status change the backend refuses"
