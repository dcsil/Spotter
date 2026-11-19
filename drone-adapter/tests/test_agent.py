import pytest

from adapter.agent import Agent, Limits

from .conftest import task, wait_for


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


def test_after_a_restart_an_arrived_task_is_not_flown_again(backend, wildbridge, sim):
    backend.task = task(status="arrived")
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
