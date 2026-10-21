import json

import pytest
from sqlmodel import select

from app.models import Detection, Incident

WORKER = {"X-Worker-Key": "worker-key"}
JPEG = b"\xff\xd8\xff\xe0fake-jpeg"


def detection(**overrides):
    return {
        "schema_version": "1.0",
        "detection_id": "det_1",
        "event_id": "evt_demo1",
        "drone_id": "drn_01",
        "video_session_id": "drone1",
        "zone_id": "zone_restricted_1",
        "track_id": 7,
        "type": "zone_breach",
        "confidence": 0.8,
        "captured_at": "2026-10-20T12:00:00Z",
        "inferred_at": "2026-10-20T12:00:00.300Z",
        "media_time_s": 12.5,
        "model_version": "yolo11n",
        "bbox": [1, 2, 3, 4],
    } | overrides


def report(api, snapshot=JPEG, headers=WORKER, **overrides):
    files = {"snapshot": ("frame.jpg", snapshot, "image/jpeg")} if snapshot is not None else None
    return api.post(
        "/v1/detections", data={"detection": json.dumps(detection(**overrides))}, files=files, headers=headers
    )


def test_creates_incident_detection_and_snapshot(api, session):
    r = report(api)
    assert r.status_code == 201
    assert r.json()["duplicate"] is False
    assert r.json()["new_incident"] is True

    incident = session.exec(select(Incident)).one()
    assert str(incident.id) == r.json()["incident_id"]
    assert incident.status == "new"
    assert incident.zone_revision == 1
    assert incident.first_captured_at == incident.last_captured_at
    assert api.store.get_snapshot(incident.evidence_ref)[0] == JPEG
    assert incident.detection_count == 1

    det = session.exec(select(Detection)).one()
    assert det.incident_id == incident.id
    assert det.media_time_s == 12.5
    assert det.payload["bbox"] == [1, 2, 3, 4]


def test_retry_is_not_duplicated(api, session):
    first = report(api).json()
    r = report(api)
    assert r.status_code == 200
    assert r.json() == {"incident_id": first["incident_id"], "new_incident": False, "duplicate": True}
    assert len(session.exec(select(Incident)).all()) == 1


def test_same_track_within_window_folds(api, session):
    first = report(api, confidence=0.5).json()
    r = report(api, detection_id="det_2", confidence=0.9, captured_at="2026-10-20T12:00:40Z", snapshot=JPEG + b"2")
    assert r.status_code == 200
    assert r.json() == {"incident_id": first["incident_id"], "new_incident": False, "duplicate": False}

    incident = session.exec(select(Incident)).one()
    session.refresh(incident)
    assert incident.detection_count == 2
    assert incident.confidence == 0.9
    assert incident.last_captured_at.isoformat() == "2026-10-20T12:00:40+00:00"
    assert api.store.get_snapshot(incident.evidence_ref)[0] == JPEG + b"2"
    assert len(session.exec(select(Detection)).all()) == 2


def test_less_confident_fold_keeps_snapshot(api, session):
    report(api, confidence=0.9)
    report(api, detection_id="det_2", confidence=0.4, captured_at="2026-10-20T12:00:10Z", snapshot=JPEG + b"2")
    incident = session.exec(select(Incident)).one()
    session.refresh(incident)
    assert incident.confidence == 0.9
    assert api.store.get_snapshot(incident.evidence_ref)[0] == JPEG


def test_late_arriving_earlier_detection_folds(api, session):
    report(api)
    report(api, detection_id="det_2", captured_at="2026-10-20T11:59:30Z")
    incident = session.exec(select(Incident)).one()
    session.refresh(incident)
    assert incident.first_captured_at.isoformat() == "2026-10-20T11:59:30+00:00"
    assert incident.last_captured_at.isoformat() == "2026-10-20T12:00:00+00:00"


@pytest.mark.parametrize(
    "overrides",
    [{"track_id": 8}, {"captured_at": "2026-10-20T12:01:01Z"}],
    ids=["other-track", "after-window"],
)
def test_new_incident_when_not_foldable(api, session, overrides):
    report(api)
    r = report(api, detection_id="det_2", **overrides)
    assert r.status_code == 201 and r.json()["new_incident"] is True
    assert len(session.exec(select(Incident)).all()) == 2


def test_folds_into_dismissed_incident(api, auth, session):
    first = report(api).json()
    api.post(f"/v1/incidents/{first['incident_id']}/dismiss", headers=auth)
    assert (
        report(api, detection_id="det_2", captured_at="2026-10-20T12:00:20Z").json()["incident_id"]
        == first["incident_id"]
    )


def test_without_snapshot(api, session):
    assert report(api, snapshot=None).status_code == 201
    assert session.exec(select(Incident)).one().evidence_ref is None


def test_needs_worker_key(api, auth):
    assert report(api, headers={}).status_code == 401
    assert report(api, headers={"X-Worker-Key": "wrong"}).status_code == 403
    assert report(api, headers=auth).status_code == 401


@pytest.mark.parametrize(
    "overrides",
    [
        {"zone_id": "nope"},
        {"video_session_id": "nope"},
        {"drone_id": "drn_x"},
        {"event_id": "evt_x"},
        {"confidence": 1.5},
        {"type": "fight"},
        {"schema_version": "2.0"},
        {"captured_at": "2026-10-20T12:00:00"},
        {"detection_id": "../etc"},
        {"extra_field": 1},
    ],
    ids=["zone", "session", "drone", "event", "confidence", "type", "version", "naive-time", "unsafe-id", "extra"],
)
def test_bad_detection_is_rejected_and_nothing_stored(api, session, overrides):
    assert report(api, **overrides).status_code == 422
    assert session.exec(select(Incident)).first() is None
    assert api.store._client.list_objects_v2(Bucket=api.store.bucket).get("KeyCount") == 0


def test_not_json(api):
    r = api.post("/v1/detections", data={"detection": "nope"}, headers=WORKER)
    assert r.status_code == 422


def test_snapshot_must_be_jpeg(api):
    assert report(api, snapshot=b"<svg/>").status_code == 422


def test_snapshot_size_limit(api, monkeypatch):
    monkeypatch.setattr("app.incidents.ingest.MAX_SNAPSHOT_BYTES", 10)
    assert report(api, snapshot=JPEG).status_code == 413


@pytest.mark.parametrize(
    "overrides",
    [
        {"track_id": 2**31},
        {"media_time_s": float("inf")},
        {"bbox": [float("nan"), 1, 2, 3]},
        {"captured_at": "9999-12-31T23:59:59-23:59"},
        {"captured_at": "0001-01-01T00:00:00+05:00"},
        {"model_version": "yolo\u0000"},
    ],
    ids=["track-overflow", "inf", "nan", "year-9999", "year-1", "nul"],
)
def test_out_of_range_values_are_422_not_500(api, session, overrides):
    assert report(api, **overrides).status_code == 422
    assert session.exec(select(Incident)).first() is None


def test_validation_errors_use_standard_shape(api):
    detail = report(api, confidence=2).json()["detail"]
    assert isinstance(detail, list) and detail[0]["loc"][-1] == "confidence"


def test_zone_on_another_session_is_rejected(api, session):
    from app.models import EventZone

    zone = session.get(EventZone, "zone_restricted_1")
    session.add(
        EventZone(
            id="zone_other",
            event_id=zone.event_id,
            video_session_id=zone.video_session_id,
            name="Other",
            type=zone.type,
            polygon=zone.polygon,
            pin_x=0.5,
            pin_y=0.5,
        )
    )
    session.commit()
    from app.models import VideoSession

    session.add(VideoSession(id="drone2", event_id=zone.event_id, drone_id="drn_01", stream_path="drone2"))
    session.commit()
    assert report(api, video_session_id="drone2", zone_id="zone_restricted_1").status_code == 422


def test_snapshot_key_layout(api, session):
    report(api)
    assert session.exec(select(Incident)).one().evidence_ref.startswith("snapshots/evt_demo1/drone1/")


def test_concurrent_retry_becomes_duplicate(api, session, monkeypatch):
    first = report(api).json()
    # Simulate the retry missing the up-front check, as a concurrent request would.
    real_get = type(session).get
    calls = {"n": 0}

    def get(self, model, ident, **kw):
        if model is Detection and calls["n"] == 0:
            calls["n"] += 1
            return None
        return real_get(self, model, ident, **kw)

    monkeypatch.setattr(type(session), "get", get)
    original = session.exec(select(Incident)).one().evidence_ref
    r = report(api, snapshot=JPEG + b"loser")
    assert r.status_code == 200
    assert r.json() == {"incident_id": first["incident_id"], "new_incident": False, "duplicate": True}
    assert len(session.exec(select(Incident)).all()) == 1
    assert api.store.get_snapshot(original)[0] == JPEG
