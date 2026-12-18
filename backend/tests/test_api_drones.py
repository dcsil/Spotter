import pytest
from sqlmodel import select

from app.config import get_settings
from app.models import WatchStation
from app.seed import seed

AGENT = {"X-Agent-Key": "agent-key"}
NORTH_GATE = {
    "name": "North gate",
    "latitude": 43.6629,
    "longitude": -79.3957,
    "altitude_m": 40,
    "heading_deg": 90,
    "gimbal_pitch_deg": -90,
}
POSE = {k: v for k, v in NORTH_GATE.items() if k != "name"}


@pytest.fixture
def agent_api(api, monkeypatch):
    monkeypatch.setenv("DRONE_AGENT_KEY", "agent-key")
    get_settings.cache_clear()
    return api


def register(api, drone_id="drn_01", **body):
    body = {"name": "Drone 1", "model": "DJI Mini 4 Pro", "adapter": "wildbridge"} | body
    return api.put(f"/v1/agent/drones/{drone_id}", json=body, headers=AGENT)


def beat(api, drone_id="drn_01", telemetry=None):
    return api.post(f"/v1/agent/drones/{drone_id}/heartbeat", json={"telemetry": telemetry}, headers=AGENT)


def report(api, task_id, status, drone_id="drn_01", detail=None):
    return api.put(
        f"/v1/agent/drones/{drone_id}/tasks/{task_id}/status", json={"status": status, "detail": detail}, headers=AGENT
    )


def send(api, auth, body, drone_id="drn_01"):
    return api.post(f"/v1/drones/{drone_id}/tasks", json=body, headers=auth)


def test_agent_routes_need_the_agent_key(agent_api):
    body = {"name": "Drone 1", "adapter": "wildbridge"}
    assert agent_api.put("/v1/agent/drones/drn_01", json=body).status_code == 401
    assert agent_api.put("/v1/agent/drones/drn_01", json=body, headers={"X-Agent-Key": "nope"}).status_code == 403
    # The worker key reports detections; it must not be able to fly drones.
    assert agent_api.put("/v1/agent/drones/drn_01", json=body, headers={"X-Agent-Key": "worker-key"}).status_code == 403


def test_agent_key_unset_refuses_everyone(api):
    assert register(api).status_code == 403


def test_supervisor_routes_need_login(agent_api):
    assert agent_api.get("/v1/drones").status_code == 401
    assert agent_api.post("/v1/drones/drn_01/tasks", json={"pose": POSE}).status_code == 401
    assert agent_api.put("/v1/events/evt_demo1/stations/gate", json=NORTH_GATE).status_code == 401


def test_register_returns_where_to_publish_video(agent_api):
    r = register(agent_api)
    assert r.status_code == 200
    assert r.json() == {
        "drone_id": "drn_01",
        "video": {
            "video_session_id": "drone1",
            "stream_path": "drone1",
            "whip_url": "http://localhost:8889/drone1/whip",
            "rtsp_url": "rtsp://localhost:8554/drone1",
        },
        "heartbeat_interval_s": 1.0,
    }


def test_register_a_new_drone_without_a_video_session(agent_api, auth):
    r = register(agent_api, "drn_09", name="Mavic", model="DJI Mavic 3E")
    assert r.status_code == 200 and r.json()["video"] is None
    drones = {d["id"]: d for d in agent_api.get("/v1/drones", headers=auth).json()}
    assert drones["drn_09"]["adapter"] == "wildbridge" and drones["drn_09"]["online"] is True


def test_heartbeat_needs_registration_and_stores_telemetry(agent_api, auth):
    assert beat(agent_api).status_code == 404  # seeded, but no adapter has registered it
    register(agent_api)
    telemetry = {"latitude": 43.66, "longitude": -79.39, "altitude_m": 12.5, "battery_percent": 81, "x": 1}
    r = beat(agent_api, telemetry=telemetry)
    assert r.status_code == 200 and r.json() == {"task": None}
    drone = next(d for d in agent_api.get("/v1/drones", headers=auth).json() if d["id"] == "drn_01")
    assert drone["online"] is True
    assert drone["telemetry"]["altitude_m"] == 12.5 and drone["telemetry"]["battery_percent"] == 81


def test_station_task_through_to_arrival(agent_api, auth):
    assert agent_api.put("/v1/events/evt_demo1/stations/north_gate", json=NORTH_GATE, headers=auth).status_code == 200
    register(agent_api)
    r = send(agent_api, auth, {"station_id": "north_gate"})
    assert r.status_code == 201
    task = r.json()
    assert (
        task["status"] == "pending" and task["station_id"] == "north_gate" and task["created_by"] == "sup@spotter.dev"
    )
    assert {k: task[k] for k in POSE} == POSE

    assert beat(agent_api).json()["task"]["id"] == task["id"]
    assert report(agent_api, task["id"], "accepted").json()["status"] == "accepted"
    assert report(agent_api, task["id"], "accepted").status_code == 200  # repeats are harmless
    assert report(agent_api, task["id"], "arrived").json()["status"] == "arrived"
    # Arrived stays open: the drone keeps watching until it is sent elsewhere or cancelled.
    assert beat(agent_api).json()["task"]["status"] == "arrived"
    drone = next(d for d in agent_api.get("/v1/drones", headers=auth).json() if d["id"] == "drn_01")
    assert drone["task"]["id"] == task["id"]


def test_moving_a_station_does_not_move_a_task(agent_api, auth):
    agent_api.put("/v1/events/evt_demo1/stations/north_gate", json=NORTH_GATE, headers=auth)
    task = send(agent_api, auth, {"station_id": "north_gate"}).json()
    agent_api.put("/v1/events/evt_demo1/stations/north_gate", json=NORTH_GATE | {"altitude_m": 80}, headers=auth)
    tasks = agent_api.get("/v1/drones/drn_01/tasks", headers=auth).json()
    assert tasks[0]["id"] == task["id"] and tasks[0]["altitude_m"] == 40


def test_new_task_replaces_the_open_one(agent_api, auth):
    register(agent_api)
    first = send(agent_api, auth, {"pose": POSE}).json()
    report(agent_api, first["id"], "accepted")
    second = send(agent_api, auth, {"pose": POSE | {"heading_deg": 270}}).json()
    assert beat(agent_api).json()["task"]["id"] == second["id"]
    tasks = {t["id"]: t for t in agent_api.get("/v1/drones/drn_01/tasks", headers=auth).json()}
    assert tasks[first["id"]]["status"] == "cancelled"
    assert tasks[first["id"]]["detail"] == f"Replaced by task {second['id']}"
    # The adapter learns of it when its report is refused.
    assert report(agent_api, first["id"], "arrived").status_code == 409


def test_cancel_leaves_the_drone_with_no_task(agent_api, auth):
    register(agent_api)
    task = send(agent_api, auth, {"pose": POSE}).json()
    r = agent_api.post(f"/v1/drones/drn_01/tasks/{task['id']}/cancel", headers=auth)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert r.json()["detail"] == "Cancelled by sup@spotter.dev"
    assert beat(agent_api).json() == {"task": None}
    assert agent_api.post(f"/v1/drones/drn_01/tasks/{task['id']}/cancel", headers=auth).status_code == 409


def test_agent_can_only_move_a_task_forward(agent_api, auth):
    register(agent_api)
    task = send(agent_api, auth, {"pose": POSE}).json()
    assert report(agent_api, task["id"], "arrived").status_code == 409  # skipped accepted
    assert report(agent_api, task["id"], "cancelled").status_code == 409  # only a supervisor cancels
    r = report(agent_api, task["id"], "rejected", detail="Manual override active on the controller")
    assert r.status_code == 200 and r.json()["detail"] == "Manual override active on the controller"
    assert report(agent_api, task["id"], "accepted").status_code == 409
    assert beat(agent_api).json() == {"task": None}


def test_pilot_takeover_after_arrival_fails_the_task(agent_api, auth):
    register(agent_api)
    task = send(agent_api, auth, {"pose": POSE}).json()
    report(agent_api, task["id"], "accepted")
    report(agent_api, task["id"], "arrived")
    assert report(agent_api, task["id"], "failed", detail="Pilot took over").json()["status"] == "failed"


def test_a_drone_cannot_report_another_drones_task(agent_api, auth):
    register(agent_api)
    register(agent_api, "drn_02", name="Drone 2")
    task = send(agent_api, auth, {"pose": POSE}).json()
    assert report(agent_api, task["id"], "accepted", drone_id="drn_02").status_code == 404
    assert agent_api.post(f"/v1/drones/drn_02/tasks/{task['id']}/cancel", headers=auth).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"pose": POSE | {"altitude_m": 150}},  # above the 120 m ceiling
        {"pose": POSE | {"altitude_m": 1}},
        {"pose": POSE | {"gimbal_pitch_deg": 10}},  # camera above the horizon
        {"pose": POSE | {"heading_deg": 360}},
        {"pose": POSE | {"latitude": 91}},
        {"station_id": "north_gate", "pose": POSE},
        {},
    ],
)
def test_task_validation(agent_api, auth, body):
    assert send(agent_api, auth, body).status_code == 422


def test_task_targets_must_exist(agent_api, auth):
    assert send(agent_api, auth, {"pose": POSE}, drone_id="drn_99").status_code == 404
    assert send(agent_api, auth, {"station_id": "nowhere"}).status_code == 404


def test_stations_are_per_event(agent_api, auth):
    assert agent_api.put("/v1/events/evt_nope/stations/gate", json=NORTH_GATE, headers=auth).status_code == 404
    assert agent_api.get("/v1/events/evt_nope/stations", headers=auth).status_code == 404
    agent_api.put("/v1/events/evt_demo1/stations/gate", json=NORTH_GATE, headers=auth)
    stations = agent_api.get("/v1/events/evt_demo1/stations", headers=auth).json()
    # The seed config pre-loads stations on evt_demo1; the PUT one must be among them.
    assert {"id": "gate", "event_id": "evt_demo1", **NORTH_GATE} in stations
    assert agent_api.put("/v1/events/evt_demo1/stations/bad id", json=NORTH_GATE, headers=auth).status_code == 422


def test_seed_loads_stations(session, demo_config):
    raw = demo_config.model_dump(mode="json") | {"stations": [{"id": "north_gate", **NORTH_GATE}]}
    stats = seed(session, type(demo_config).model_validate(raw))
    assert stats["station created"] == 1
    station = session.exec(select(WatchStation)).one()
    assert (station.event_id, station.heading_deg, station.gimbal_pitch_deg) == ("evt_demo1", 90, -90)
    assert seed(session, type(demo_config).model_validate(raw))["station unchanged"] == 1


WORKER = {"X-Worker-Key": "worker-key"}
TELEMETRY = {"latitude": 43.6629, "longitude": -79.3957, "altitude_m": 40, "heading_deg": 90, "gimbal_pitch_deg": -90}


def pose_of(api, session_id="drone1"):
    return api.get(f"/v1/worker/video-sessions/{session_id}/pose", headers=WORKER)


def test_worker_reads_the_drone_pose(agent_api):
    register(agent_api)
    assert pose_of(agent_api).json() == {"telemetry": None, "age_s": None, "camera_hfov_deg": 64.0}
    beat(agent_api, telemetry=TELEMETRY)
    body = pose_of(agent_api).json()
    assert body["camera_hfov_deg"] == 64.0
    assert 0 <= body["age_s"] < 5
    assert {k: body["telemetry"][k] for k in TELEMETRY} == TELEMETRY


def test_pose_is_null_once_the_drone_goes_quiet(agent_api, session):
    from datetime import timedelta

    from app.db import utcnow
    from app.models import Drone

    register(agent_api)
    beat(agent_api, telemetry=TELEMETRY)
    drone = session.get(Drone, "drn_01")
    drone.last_seen_at = utcnow() - timedelta(seconds=6)
    session.add(drone)
    session.commit()
    # Still online, but the worker sees how old the telemetry is.
    assert pose_of(agent_api).json()["age_s"] == pytest.approx(6, abs=1)
    drone.last_seen_at = utcnow() - timedelta(seconds=30)
    session.add(drone)
    session.commit()
    assert pose_of(agent_api).json()["telemetry"] is None


def test_unconfigured_model_has_no_field_of_view(agent_api, auth):
    register(agent_api, model="Homebuilt quad")
    beat(agent_api, telemetry=TELEMETRY)
    assert pose_of(agent_api).json()["camera_hfov_deg"] is None
    [drone] = [d for d in agent_api.get("/v1/drones", headers=auth).json() if d["id"] == "drn_01"]
    assert drone["camera_hfov_deg"] is None


def test_drones_list_their_field_of_view(agent_api, auth):
    register(agent_api)
    [drone] = [d for d in agent_api.get("/v1/drones", headers=auth).json() if d["id"] == "drn_01"]
    assert drone["camera_hfov_deg"] == 64.0


def test_pose_route_needs_the_worker_key(agent_api):
    assert agent_api.get("/v1/worker/video-sessions/drone1/pose").status_code == 401
    # The drone agent's key doesn't read worker routes.
    assert pose_of(agent_api).status_code == 200
    wrong_key = {"X-Worker-Key": "agent-key"}
    assert agent_api.get("/v1/worker/video-sessions/drone1/pose", headers=wrong_key).status_code == 403
    assert pose_of(agent_api, "nope").status_code == 404
