import httpx
import pytest

from adapter.agent import Agent, Limits
from adapter.drone import CommandRejected, DroneState

from .conftest import HOME, task, wait_for


def run_until(agent, condition, timeout=5.0):
    return wait_for(lambda: (agent.step(), condition())[1], timeout)


def make(backend, wildbridge, **limits):
    return Agent(backend, wildbridge, Limits(**limits))


def test_flies_to_the_task_and_reports_arrival(backend, wildbridge, sim):
    backend.task = task(north_m=100, heading_deg=90, gimbal_pitch_deg=-60)
    agent = make(backend, wildbridge)
    assert run_until(agent, lambda: backend.statuses() == ["accepted", "arrived"])
    t = sim.drone.telemetry()
    assert t["location"]["altitude"] == pytest.approx(30, abs=0.5)
    assert abs(t["heading"] - 90) < 4 and sim.drone.gimbal_pitch == -60
    # On station it keeps watching: no more reports, no more commands.
    seq = sim.drone.seq
    for _ in range(5):
        agent.step()
    assert backend.statuses() == ["accepted", "arrived"] and sim.drone.seq == seq
    assert backend.telemetry[-1]["latitude"] > 43.6629


def test_rejects_a_task_too_far_from_home(backend, wildbridge, sim):
    backend.task = task(north_m=900)
    make(backend, wildbridge, max_distance_from_home_m=500).step()
    assert backend.reports[0][1] == "rejected" and "beyond this drone's limit of 500 m" in backend.reports[0][2]
    assert sim.drone.seq == 0  # never sent


def test_rejects_a_task_above_the_altitude_limit(backend, wildbridge, sim):
    backend.task = task(altitude_m=60)
    make(backend, wildbridge, max_altitude_m=50).step()
    assert backend.statuses() == ["rejected"] and sim.drone.seq == 0


def test_rejects_while_the_pilot_has_manual_override(backend, wildbridge, sim):
    sim.drone.manual_override = True
    wait_for(lambda: wildbridge.state().telemetry["manual_override"])
    backend.task = task()
    make(backend, wildbridge).step()
    assert backend.reports[0][1] == "rejected" and "Manual override" in backend.reports[0][2]
    assert sim.drone.seq == 0


def test_pilot_takeover_mid_flight_fails_the_task(backend, wildbridge, sim):
    backend.task = task(north_m=400)
    agent = make(backend, wildbridge, max_distance_from_home_m=1000)
    agent.step()
    assert backend.statuses() == ["accepted"]
    sim.drone.manual_override, sim.drone.target = True, None
    assert run_until(agent, lambda: backend.statuses() == ["accepted", "failed"])
    assert "pilot took over" in backend.reports[-1][2]
    assert agent.active is None


def test_cancel_stops_the_drone_where_it_is(backend, wildbridge, sim):
    backend.task = task(north_m=400)
    agent = make(backend, wildbridge, max_distance_from_home_m=1000)
    agent.step()
    assert wait_for(lambda: sim.drone.telemetry()["location"]["latitude"] > 43.6629 + 0.0003)
    backend.cancel()
    agent.step()
    assert sim.drone.target is None  # aborted: hovering
    where = sim.drone.telemetry()["location"]
    agent.step()
    assert sim.drone.telemetry()["location"] == where


def test_a_new_task_replaces_the_one_in_flight(backend, wildbridge, sim):
    backend.task = task("t1", north_m=400)
    agent = make(backend, wildbridge, max_distance_from_home_m=1000)
    agent.step()
    backend.cancelled.add("t1")
    backend.task = task("t2", north_m=50, east_m=50)
    assert run_until(agent, lambda: ("t2", "arrived", None) in backend.reports)
    assert [r for r in backend.reports if r[0] == "t1"] == [("t1", "accepted", None)]
    assert sim.drone.seq == 2


def test_gives_up_after_the_arrival_timeout(backend, wildbridge, sim):
    now = [0.0]
    backend.task = task(north_m=400)
    agent = Agent(
        backend, wildbridge, Limits(max_distance_from_home_m=1000, arrival_timeout_s=60), clock=lambda: now[0]
    )
    sim.drone.manual_override = False
    agent.step()
    sim.drone.target.speed = 0  # stuck, e.g. a headwind
    now[0] = 61
    agent.step()
    assert backend.statuses() == ["accepted", "failed"] and "within 60 s" in backend.reports[-1][2]
    assert sim.drone.target is None


def put_drone_at(sim, wildbridge, t):
    with sim.drone.lock:
        sim.drone.lat, sim.drone.lon, sim.drone.alt = t.latitude, t.longitude, t.altitude_m
    assert wait_for(lambda: abs(wildbridge.state().telemetry["altitude_m"] - t.altitude_m) < 0.01)


def test_after_a_restart_an_arrived_task_is_not_flown_again(backend, wildbridge, sim):
    backend.task = task(status="arrived")
    put_drone_at(sim, wildbridge, backend.task)
    agent = make(backend, wildbridge)
    agent.step()
    agent.step()
    assert sim.drone.seq == 0 and backend.reports == [] and agent.active.arrived


def test_after_a_restart_an_accepted_task_is_resumed(backend, wildbridge, sim):
    backend.task = task(status="accepted")
    assert run_until(make(backend, wildbridge), lambda: backend.statuses() == ["arrived"])
    assert sim.drone.seq == 1


def test_waits_for_the_drone_before_starting(backend, sim):
    class NoLink:
        def state(self):
            return None

    backend.task = task()
    make(backend, NoLink()).step()
    assert backend.reports == [] and backend.telemetry == [None]


def test_an_arrived_task_handed_over_mid_run_is_flown(backend, wildbridge, sim):
    # E.g. the task in flight was cancelled and an older, still-open one comes back: it must be flown, not
    # adopted where the drone happens to be.
    backend.task = task("t1", north_m=400)
    agent = make(backend, wildbridge, max_distance_from_home_m=1000)
    agent.step()
    backend.cancelled.add("t1")
    backend.task = task("t0", north_m=50, status="arrived")
    agent.step()
    assert sim.drone.seq == 2 and sim.drone.target.lat == backend.task.latitude
    assert run_until(agent, lambda: ("t0", "arrived", None) in backend.reports)


class Link:
    """The real WildBridge client, with switches to drop the telemetry link or fail commands."""

    def __init__(self, wildbridge):
        self.wb, self.up = wildbridge, True
        self.fail: dict[str, Exception] = {}  # command name -> raised once
        self.calls: list[str] = []

    def state(self):
        return self.wb.state() if self.up else None

    def _call(self, name, *args):
        self.calls.append(name)
        if error := self.fail.pop(name, None):
            raise error
        return getattr(self.wb, name)(*args)

    def goto(self, *args):
        return self._call("goto", *args)

    def gimbal_pitch(self, *args):
        return self._call("gimbal_pitch", *args)

    def abort(self):
        return self._call("abort")


def flying_t1(backend, wildbridge, sim, drone=None):
    backend.task = task("t1", north_m=400)
    agent = make(backend, drone or wildbridge, max_distance_from_home_m=500)
    agent.step()
    assert backend.statuses() == ["accepted"] and sim.drone.target is not None
    backend.cancelled.add("t1")
    return agent


# Laith's review, 1: a replaced task must not leave the old flight running.


def test_a_rejected_replacement_stops_the_old_flight(backend, wildbridge, sim):
    agent = flying_t1(backend, wildbridge, sim)
    backend.task = task("t2", north_m=900)  # over the 500 m limit
    agent.step()
    assert backend.reports[-1][:2] == ("t2", "rejected")
    assert sim.drone.target is None  # aborted: hovering, not still flying to t1
    assert agent.active is None and not agent.stop_pending


def test_a_replacement_with_no_drone_link_still_stops_the_old_flight(backend, wildbridge, sim):
    link = Link(wildbridge)
    agent = flying_t1(backend, wildbridge, sim, link)
    link.up = False  # telemetry lost: the new task has to wait
    backend.task = task("t2", north_m=50)
    agent.step()
    assert sim.drone.target is None and link.calls.count("goto") == 1
    link.up = True  # back: the new task is flown
    assert run_until(agent, lambda: ("t2", "arrived", None) in backend.reports)


def test_a_failed_stop_is_retried_until_it_goes_through(backend, wildbridge, sim):
    link = Link(wildbridge)
    agent = flying_t1(backend, wildbridge, sim, link)
    link.fail["abort"] = httpx.ConnectError("phone unreachable")
    backend.task = task("t2", north_m=900)
    agent.step()
    assert sim.drone.target is not None and agent.stop_pending  # the stop didn't reach it
    agent.step()
    assert sim.drone.target is None and not agent.stop_pending
    assert link.calls.count("abort") == 2


def test_a_replacement_that_starts_takes_over_without_a_stop(backend, wildbridge, sim):
    link = Link(wildbridge)
    agent = flying_t1(backend, wildbridge, sim, link)
    backend.task = task("t2", north_m=50, east_m=50)
    agent.step()
    assert "abort" not in link.calls and not agent.stop_pending
    assert agent.active.task.id == "t2" and sim.drone.seq == 2


def test_a_replacement_the_pilot_blocks_sends_no_stop(backend, wildbridge, sim):
    link = Link(wildbridge)
    agent = flying_t1(backend, wildbridge, sim, link)
    sim.drone.manual_override = True
    wait_for(lambda: wildbridge.state().telemetry["manual_override"])
    backend.task = task("t2", north_m=50)
    agent.step()
    assert "abort" not in link.calls and not agent.stop_pending  # the pilot has it
    assert backend.reports[-1][:2] == ("t2", "rejected")


# Laith's review, 2: a failed tilt must not leave a flight running.


@pytest.mark.parametrize(
    ("error", "status"),
    [(CommandRejected("gimbal busy"), "rejected"), (httpx.ConnectError("phone unreachable"), "failed")],
)
def test_a_failed_tilt_starts_no_flight(backend, wildbridge, sim, error, status):
    link = Link(wildbridge)
    link.fail["gimbal_pitch"] = error
    backend.task = task()
    agent = make(backend, link)
    agent.step()
    assert backend.statuses() == [status]
    assert "goto" not in link.calls and sim.drone.seq == 0 and sim.drone.target is None
    assert agent.active is None


def test_a_failed_tilt_on_a_replacement_stops_the_old_flight(backend, wildbridge, sim):
    link = Link(wildbridge)
    agent = flying_t1(backend, wildbridge, sim, link)
    link.fail["gimbal_pitch"] = CommandRejected("gimbal busy")
    backend.task = task("t2", north_m=50)
    agent.step()
    assert backend.reports[-1][:2] == ("t2", "rejected")
    assert sim.drone.target is None and sim.drone.seq == 1


# Laith's review, 3: a task that already started can only fail, never be rejected (the backend answers 409).


def test_after_a_restart_with_manual_override_an_accepted_task_fails_once(backend, wildbridge, sim):
    sim.drone.manual_override = True
    wait_for(lambda: wildbridge.state().telemetry["manual_override"])
    backend.task = task(status="accepted")
    agent = make(backend, wildbridge)
    for _ in range(3):
        agent.step()
    assert backend.statuses() == ["failed"] and "Manual override" in backend.reports[0][2]
    assert sim.drone.seq == 0


def test_after_a_restart_an_accepted_task_outside_the_limits_fails(backend, wildbridge, sim):
    backend.task = task(status="accepted", north_m=900)
    agent = make(backend, wildbridge, max_distance_from_home_m=500)
    agent.step()
    agent.step()
    assert backend.statuses() == ["failed"] and sim.drone.seq == 0


def test_an_arrived_task_handed_over_mid_run_under_manual_override_fails(backend, wildbridge, sim):
    agent = flying_t1(backend, wildbridge, sim)
    sim.drone.manual_override = True
    wait_for(lambda: wildbridge.state().telemetry["manual_override"])
    backend.task = task("t0", north_m=50, status="arrived")
    agent.step()
    agent.step()
    assert backend.reports[-1][:2] == ("t0", "failed")


@pytest.mark.parametrize(("status", "expected"), [("accepted", "failed"), ("arrived", "failed")])
def test_a_drone_refusing_a_started_task_fails_it(backend, wildbridge, sim, status, expected):
    link = Link(wildbridge)
    link.fail["goto"] = CommandRejected("Manual override active")
    backend.task = task(status=status)
    agent = make(backend, link)
    agent._first_step = False  # mid-run, so an arrived task is flown rather than adopted
    agent.step()
    assert backend.statuses() == [expected]


# Arrival is checked against where the drone is, not only what WildBridge flags.


def test_after_a_restart_an_arrived_task_the_drone_isnt_at_is_flown_again(backend, wildbridge, sim):
    backend.task = task(status="arrived", north_m=100)  # the drone is still at home
    agent = make(backend, wildbridge)
    agent.step()
    assert sim.drone.seq == 1 and sim.drone.target.lat == backend.task.latitude
    assert run_until(agent, lambda: agent.active.arrived)
    assert backend.reports == [("t1", "arrived", None)]  # arrived -> arrived: no change for the backend


class Reporting:
    """A drone that only reports: whatever telemetry and reached seq the test sets."""

    def __init__(self, telemetry):
        self.telemetry, self.reached_seq, self.seq = telemetry, None, 0

    def state(self):
        return DroneState(dict(self.telemetry), self.reached_seq)

    def goto(self, *args):
        self.seq += 1
        return self.seq

    def gimbal_pitch(self, pitch):
        pass

    def abort(self):
        pass


def test_arrival_needs_the_drone_to_be_there_not_just_the_reached_flag(backend):
    t = task(north_m=100)
    home = {"latitude": HOME[0], "longitude": HOME[1], "altitude_m": 10.0, "home_latitude": HOME[0]}
    drone = Reporting(home | {"home_longitude": HOME[1]})
    backend.task = t
    agent = make(backend, drone)
    agent.step()
    # WildBridge's race: the last target's reached flag next to the new goto's seq, while still at home.
    drone.reached_seq = 1
    agent.step()
    assert backend.statuses() == ["accepted"] and not agent.active.arrived
    drone.telemetry |= {"latitude": t.latitude + 2e-5, "longitude": t.longitude, "altitude_m": 30.8}  # ~2 m off
    agent.step()
    assert backend.statuses() == ["accepted", "arrived"] and agent.active.arrived


def test_after_a_restart_before_telemetry_an_arrived_task_is_still_adopted(backend, wildbridge, sim):
    # The adapter's first heartbeat goes out before the first telemetry line comes in.
    backend.task = task(status="arrived")
    put_drone_at(sim, wildbridge, backend.task)
    link = Link(wildbridge)
    link.up = False
    agent = make(backend, link)
    agent.step()
    link.up = True
    agent.step()
    agent.step()
    assert "goto" not in link.calls and backend.reports == [] and agent.active.arrived
