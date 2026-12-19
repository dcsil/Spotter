from datetime import UTC, datetime

import pytest

from app.models import Incident, IncidentStatus


def add_incident(session, **overrides) -> Incident:
    now = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)
    values = {
        "zone_id": "zone_restricted_1",
        "zone_revision": 1,
        "type": "zone_breach",
        "confidence": 0.8,
        "track_id": 7,
        "first_captured_at": now,
        "last_captured_at": now,
    }
    incident = Incident(**(values | overrides))
    session.add(incident)
    session.commit()
    session.refresh(incident)
    return incident


def test_event_with_sessions_and_zones(api, auth):
    event = api.get("/v1/events/evt_demo1", headers=auth).json()
    assert event["video_sessions"] == [
        {
            "id": "drone1",
            "drone_id": "drn_01",
            "drone_name": "Drone 1",
            "stream_path": "drone1",
            "map": {"image": "/maps/field.svg"},
        },
        {
            "id": "drone2",
            "drone_id": "drn_02",
            "drone_name": "Drone 2",
            "stream_path": "drone2",
            "map": {"image": "/maps/crowd.svg"},
        },
    ]
    zones = {z["id"]: z for z in event["zones"]}
    assert zones["zone_restricted_1"]["capacity"] is None
    assert zones["zone_crowd_1"]["capacity"] == 6
    assert api.get("/v1/events/nope", headers=auth).status_code == 404


def test_session_without_map_returns_null(api, auth, session):
    from app.models import VideoSession

    vs = session.get(VideoSession, "drone2")
    vs.map_image = vs.map_alignment = None
    session.commit()
    event = api.get("/v1/events/evt_demo1", headers=auth).json()
    assert event["video_sessions"][1]["map"] is None
    body = api.get("/v1/worker/video-sessions/drone2", headers={"X-Worker-Key": "worker-key"}).json()
    assert body["map"] is None


def test_worker_assignment(api):
    body = api.get("/v1/worker/video-sessions/drone1", headers={"X-Worker-Key": "worker-key"}).json()
    assert body["event_id"] == "evt_demo1"
    assert body["drone_id"] == "drn_01"
    assert [z["id"] for z in body["zones"]] == ["zone_restricted_1"]
    assert body["zones"][0]["capacity"] is None
    assert api.get("/v1/worker/video-sessions/nope", headers={"X-Worker-Key": "worker-key"}).status_code == 404


def test_worker_assignment_has_capacity_and_alignment(api):
    """The shape ml-workers reads: zones[].capacity and map.frame_points / map.map_points."""
    body = api.get("/v1/worker/video-sessions/drone2", headers={"X-Worker-Key": "worker-key"}).json()
    assert [(z["id"], z["capacity"]) for z in body["zones"]] == [("zone_crowd_1", 6)]
    assert set(body["map"]) == {"frame_points", "map_points"}
    assert len(body["map"]["frame_points"]) == 4 and len(body["map"]["map_points"]) == 4


def test_crowding_incident_has_count_point_and_session(api, auth, session):
    crowd = add_incident(
        session, zone_id="zone_crowd_1", type="crowding", track_id=None, people_count=9, map_x=0.25, map_y=0.75
    )
    [listed] = api.get("/v1/incidents", headers=auth).json()
    detail = api.get(f"/v1/incidents/{crowd.id}", headers=auth).json()
    for body in (listed, detail):
        assert body["type"] == "crowding"
        assert body["people_count"] == 9
        assert body["map_point"] == [0.25, 0.75]
        assert body["track_id"] is None
        assert body["video_session_id"] == "drone2"


def test_breach_incident_without_map_point(api, auth, session):
    incident = add_incident(session)
    body = api.get(f"/v1/incidents/{incident.id}", headers=auth).json()
    assert (body["type"], body["people_count"], body["map_point"]) == ("zone_breach", None, None)
    assert body["video_session_id"] == "drone1"


def test_list_and_filter_incidents(api, auth, session):
    new = add_incident(session)
    add_incident(session, status=IncidentStatus.DISMISSED, decided_by="sup", decided_at=datetime.now(UTC))

    assert len(api.get("/v1/incidents", headers=auth).json()) == 2
    [only] = api.get("/v1/incidents?status=new", headers=auth).json()
    assert only["id"] == str(new.id)
    assert only["zone_name"] == "Restricted Area"
    assert only["has_snapshot"] is False
    assert only["has_crop"] is False


def test_filter_incidents_by_event(api, auth, session):
    add_incident(session)
    assert len(api.get("/v1/incidents?event_id=evt_demo1", headers=auth).json()) == 1
    assert api.get("/v1/incidents?event_id=evt_other", headers=auth).json() == []


def test_get_incident(api, auth, session):
    incident = add_incident(session)
    assert api.get(f"/v1/incidents/{incident.id}", headers=auth).json()["track_id"] == 7
    assert api.get("/v1/incidents/00000000-0000-0000-0000-000000000000", headers=auth).status_code == 404


def test_snapshot(api, auth, session):
    api.store.put_snapshot("snapshots/evt_demo1/drone1/det_1.jpg", b"\xff\xd8jpeg")
    with_snapshot = add_incident(session, evidence_ref="snapshots/evt_demo1/drone1/det_1.jpg")
    without = add_incident(session)
    gone = add_incident(session, evidence_ref="snapshots/evt_demo1/drone1/missing.jpg")

    r = api.get(f"/v1/incidents/{with_snapshot.id}/snapshot", headers=auth)
    assert r.status_code == 200 and r.content == b"\xff\xd8jpeg"
    assert r.headers["content-type"] == "image/jpeg"
    assert api.get(f"/v1/incidents/{without.id}/snapshot", headers=auth).status_code == 404
    assert api.get(f"/v1/incidents/{gone.id}/snapshot", headers=auth).status_code == 404
    assert api.get(f"/v1/incidents/{with_snapshot.id}/snapshot").status_code == 401


def test_crop(api, auth, session):
    api.store.put_snapshot("snapshots/evt_demo1/drone1/det_1-crop.jpg", b"\xff\xd8crop")
    with_crop = add_incident(session, crop_ref="snapshots/evt_demo1/drone1/det_1-crop.jpg")
    without = add_incident(session)
    gone = add_incident(session, crop_ref="snapshots/evt_demo1/drone1/missing-crop.jpg")

    r = api.get(f"/v1/incidents/{with_crop.id}/crop", headers=auth)
    assert r.status_code == 200 and r.content == b"\xff\xd8crop"
    assert r.headers["content-type"] == "image/jpeg"
    assert api.get(f"/v1/incidents/{with_crop.id}", headers=auth).json()["has_crop"] is True
    assert api.get(f"/v1/incidents/{without.id}/crop", headers=auth).status_code == 404
    assert api.get(f"/v1/incidents/{gone.id}/crop", headers=auth).status_code == 404
    assert api.get(f"/v1/incidents/{with_crop.id}/crop").status_code == 401


@pytest.mark.parametrize("limit", [0, -5, 201])
def test_limit_out_of_range(api, auth, limit):
    assert api.get(f"/v1/incidents?limit={limit}", headers=auth).status_code == 422
