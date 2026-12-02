import json

import pytest

from app.models import EventZone

WORKER = {"X-Worker-Key": "worker-key"}
LAT, LON, STEP = 43.65, -79.38, 0.001


def corner(x: float, y: float) -> dict:
    return {"latitude": LAT + y * STEP, "longitude": LON + x * STEP}


SQUARE = [corner(0, 0), corner(1, 0), corner(1, 1), corner(0, 1)]
BIGGER = [corner(0, 0), corner(2, 0), corner(2, 2), corner(0, 2)]


def body(**overrides) -> dict:
    return {"video_session_id": "drone1", "name": "Stage", "type": "restricted", "geo_polygon": SQUARE} | overrides


def create(api, auth, **overrides):
    return api.post("/v1/events/evt_demo1/zones", headers=auth, json=body(**overrides))


def worker_zones(api, session_id="drone1") -> dict:
    zones = api.get(f"/v1/worker/video-sessions/{session_id}", headers=WORKER).json()["zones"]
    return {z["id"]: z for z in zones}


def test_create_zone_is_saved_and_reloads_in_the_same_place(api, auth):
    r = create(api, auth, type="monitor", capacity=25)
    assert r.status_code == 201
    zone = r.json()
    assert zone["id"].startswith("zone_")
    assert zone["geo_polygon"] == SQUARE
    assert (zone["polygon"], zone["pin_x"], zone["pin_y"]) == (None, None, None)
    assert (zone["revision"], zone["capacity"], zone["type"]) == (1, 25, "monitor")

    event = api.get("/v1/events/evt_demo1", headers=auth).json()
    assert {z["id"]: z for z in event["zones"]}[zone["id"]] == zone
    assert worker_zones(api)[zone["id"]]["geo_polygon"] == SQUARE


def test_new_zone_goes_to_its_video_session_only(api, auth):
    zone = create(api, auth, video_session_id="drone2").json()
    assert zone["id"] in worker_zones(api, "drone2")
    assert zone["id"] not in worker_zones(api, "drone1")


def test_seeded_zones_keep_their_frame_outline(api, auth):
    zones = {z["id"]: z for z in api.get("/v1/events/evt_demo1", headers=auth).json()["zones"]}
    seeded = zones["zone_restricted_1"]
    assert seeded["geo_polygon"] is None and len(seeded["polygon"]) == 4 and seeded["pin_x"] == 0.6
    assert worker_zones(api)["zone_restricted_1"]["geo_polygon"] is None


def test_edit_bumps_revision_for_outline_type_and_capacity_but_not_a_rename(api, auth):
    zone_id = create(api, auth).json()["id"]
    url = f"/v1/events/evt_demo1/zones/{zone_id}"

    def put(**overrides):
        r = api.put(url, headers=auth, json={k: v for k, v in body().items() if k != "video_session_id"} | overrides)
        assert r.status_code == 200
        return r.json()

    assert put(name="Renamed")["revision"] == 1
    assert put(name="Renamed")["revision"] == 1
    assert put(geo_polygon=BIGGER)["revision"] == 2
    assert put(geo_polygon=BIGGER, type="landing")["revision"] == 3
    zone = put(name="Renamed", geo_polygon=BIGGER, type="landing", capacity=10)
    assert (zone["revision"], zone["name"], zone["capacity"], zone["geo_polygon"]) == (4, "Renamed", 10, BIGGER)
    assert worker_zones(api)[zone_id]["revision"] == 4


def test_a_seeded_zone_can_get_a_ground_outline(api, auth):
    r = api.put(
        "/v1/events/evt_demo1/zones/zone_crowd_1",
        headers=auth,
        json={"name": "Crowd Area", "type": "monitor", "capacity": 6, "geo_polygon": SQUARE},
    )
    zone = r.json()
    assert zone["geo_polygon"] == SQUARE and zone["revision"] == 2
    assert len(zone["polygon"]) == 4  # the frame outline stays for replays


def test_delete_hides_the_zone_but_keeps_its_row(api, auth, session):
    zone_id = create(api, auth).json()["id"]
    assert api.delete(f"/v1/events/evt_demo1/zones/{zone_id}", headers=auth).status_code == 204
    assert zone_id not in worker_zones(api)
    event = api.get("/v1/events/evt_demo1", headers=auth).json()
    assert zone_id not in {z["id"] for z in event["zones"]}
    session.expire_all()
    assert session.get(EventZone, zone_id).deleted_at is not None
    assert api.delete(f"/v1/events/evt_demo1/zones/{zone_id}", headers=auth).status_code == 404
    update = {k: v for k, v in body().items() if k != "video_session_id"}
    assert api.put(f"/v1/events/evt_demo1/zones/{zone_id}", headers=auth, json=update).status_code == 404


def test_a_late_detection_for_a_deleted_zone_is_still_accepted(api, auth):
    zone_id = "zone_restricted_1"
    api.delete(f"/v1/events/evt_demo1/zones/{zone_id}", headers=auth)
    event = {
        "schema_version": "1.0",
        "detection_id": "det_late",
        "event_id": "evt_demo1",
        "drone_id": "drn_01",
        "video_session_id": "drone1",
        "zone_id": zone_id,
        "track_id": 7,
        "type": "zone_breach",
        "confidence": 0.8,
        "captured_at": "2026-10-20T12:00:00Z",
        "inferred_at": "2026-10-20T12:00:00.300Z",
        "media_time_s": None,
        "model_version": "test",
        "bbox": [1, 2, 3, 4],
    }
    r = api.post("/v1/detections", headers=WORKER, data={"detection": json.dumps(event)})
    assert r.status_code == 201


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"geo_polygon": [corner(0, 0), corner(1, 1), corner(2, 2)]}, "at least 1 square metre"),
        ({"geo_polygon": [corner(0, 0), corner(1, 1), corner(1, 0), corner(0, 1)]}, "cross"),
        ({"geo_polygon": [corner(0, 0), corner(1, 0), corner(1, 0), corner(0, 1)]}, "same corner"),
        ({"geo_polygon": [corner(0, 0), corner(1, 0), corner(0, 0)]}, "at least 3"),
    ],
)
def test_bad_outlines_are_rejected(api, auth, overrides, message):
    r = create(api, auth, **overrides)
    assert r.status_code == 422
    assert message in r.json()["detail"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"geo_polygon": [corner(0, 0), corner(1, 0)]},
        {"geo_polygon": [{"latitude": 95, "longitude": 0}, corner(1, 0), corner(0, 1)]},
        {"geo_polygon": [{"latitude": 0, "longitude": 200}, corner(1, 0), corner(0, 1)]},
        {"geo_polygon": [{"lat": 1, "lon": 2}, corner(1, 0), corner(0, 1)]},
        {"geo_polygon": [[LON, LAT], [LON + STEP, LAT], [LON, LAT + STEP]]},
        {"name": ""},
        {"type": "nowhere"},
        {"capacity": -1},
    ],
)
def test_malformed_bodies_are_rejected(api, auth, overrides):
    assert create(api, auth, **overrides).status_code == 422


def test_unknown_event_session_or_zone(api, auth):
    assert api.post("/v1/events/nope/zones", headers=auth, json=body()).status_code == 404
    assert create(api, auth, video_session_id="nope").status_code == 404
    update = {k: v for k, v in body().items() if k != "video_session_id"}
    assert api.put("/v1/events/evt_demo1/zones/nope", headers=auth, json=update).status_code == 404
    assert api.delete("/v1/events/evt_demo1/zones/nope", headers=auth).status_code == 404


def test_zone_of_another_event_is_not_found(api, auth, session):
    from app.models import Event

    session.add(Event(id="evt_other", name="Other"))
    session.commit()
    assert api.delete("/v1/events/evt_other/zones/zone_restricted_1", headers=auth).status_code == 404


def test_zone_routes_need_a_supervisor(api):
    assert api.post("/v1/events/evt_demo1/zones", json=body()).status_code == 401
    assert api.delete("/v1/events/evt_demo1/zones/zone_restricted_1").status_code == 401
    assert api.post("/v1/events/evt_demo1/zones", headers=WORKER, json=body()).status_code == 401


def test_seeding_again_does_not_undo_a_ground_outline(api, auth, session, demo_config):
    from app.seed import seed

    zone_id = create(api, auth).json()["id"]
    api.put(
        "/v1/events/evt_demo1/zones/zone_crowd_1",
        headers=auth,
        json={"name": "Crowd Area", "type": "monitor", "capacity": 6, "geo_polygon": SQUARE},
    )
    seed(session, demo_config)
    session.expire_all()
    assert session.get(EventZone, zone_id).geo_polygon == SQUARE
    assert session.get(EventZone, "zone_crowd_1").geo_polygon == SQUARE


def test_browser_may_delete_a_zone_from_the_dashboard_origin(api):
    """The dashboard removes zones with DELETE; without it in CORS the browser blocks the call."""
    r = api.options(
        "/v1/events/evt_demo1/zones/zone_x",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "DELETE"},
    )
    assert r.status_code == 200
    assert "DELETE" in r.headers["access-control-allow-methods"]
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
