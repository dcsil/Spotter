from datetime import UTC, datetime

import pytest

from app.models import Incident, IncidentStatus


def add_incident(session, **overrides) -> Incident:
    now = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)
    incident = Incident(
        zone_id="zone_restricted_1",
        zone_revision=1,
        type="zone_breach",
        confidence=0.8,
        track_id=7,
        first_captured_at=now,
        last_captured_at=now,
        **overrides,
    )
    session.add(incident)
    session.commit()
    session.refresh(incident)
    return incident


def test_event_with_sessions_and_zones(api, auth):
    event = api.get("/v1/events/evt_demo1", headers=auth).json()
    assert event["video_sessions"] == [
        {"id": "drone1", "drone_id": "drn_01", "drone_name": "Drone 1", "stream_path": "drone1", "map": None}
    ]
    assert event["zones"][0]["id"] == "zone_restricted_1"
    assert api.get("/v1/events/nope", headers=auth).status_code == 404


def test_worker_assignment(api):
    body = api.get("/v1/worker/video-sessions/drone1", headers={"X-Worker-Key": "worker-key"}).json()
    assert body["event_id"] == "evt_demo1"
    assert body["drone_id"] == "drn_01"
    assert [z["id"] for z in body["zones"]] == ["zone_restricted_1"]
    assert api.get("/v1/worker/video-sessions/nope", headers={"X-Worker-Key": "worker-key"}).status_code == 404


def test_list_and_filter_incidents(api, auth, session):
    new = add_incident(session)
    add_incident(session, status=IncidentStatus.DISMISSED, decided_by="sup", decided_at=datetime.now(UTC))

    assert len(api.get("/v1/incidents", headers=auth).json()) == 2
    [only] = api.get("/v1/incidents?status=new", headers=auth).json()
    assert only["id"] == str(new.id)
    assert only["zone_name"] == "Restricted Area"
    assert only["has_snapshot"] is False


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


@pytest.mark.parametrize("limit", [0, -5, 201])
def test_limit_out_of_range(api, auth, limit):
    assert api.get(f"/v1/incidents?limit={limit}", headers=auth).status_code == 422
