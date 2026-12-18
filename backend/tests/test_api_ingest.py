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


def report(api, snapshot=JPEG, headers=WORKER, crop=None, **overrides):
    files = {}
    if snapshot is not None:
        files["snapshot"] = ("frame.jpg", snapshot, "image/jpeg")
    if crop is not None:
        files["crop"] = ("crop.jpg", crop, "image/jpeg")
    return api.post(
        "/v1/detections",
        data={"detection": json.dumps(detection(**overrides))},
        files=files or None,
        headers=headers,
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
    assert incident.crop_ref is None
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


def test_stores_crop_beside_the_snapshot(api, session):
    assert report(api, crop=JPEG + b"crop").status_code == 201
    incident = session.exec(select(Incident)).one()
    assert incident.crop_ref.endswith("-crop.jpg")
    assert api.store.get_snapshot(incident.crop_ref)[0] == JPEG + b"crop"
    assert session.exec(select(Detection)).one().crop_ref == incident.crop_ref


def test_higher_confidence_fold_replaces_snapshot_and_crop(api, session):
    report(api, confidence=0.5, crop=JPEG + b"old")
    report(
        api,
        detection_id="det_2",
        confidence=0.9,
        captured_at="2026-10-20T12:00:40Z",
        snapshot=JPEG + b"2",
        crop=JPEG + b"new",
    )
    incident = session.exec(select(Incident)).one()
    session.refresh(incident)
    assert api.store.get_snapshot(incident.evidence_ref)[0] == JPEG + b"2"
    assert api.store.get_snapshot(incident.crop_ref)[0] == JPEG + b"new"


def test_fold_without_a_crop_clears_the_old_one(api, session):
    report(api, confidence=0.5, crop=JPEG + b"old")
    report(api, detection_id="det_2", confidence=0.9, captured_at="2026-10-20T12:00:40Z", snapshot=JPEG + b"2")
    incident = session.exec(select(Incident)).one()
    session.refresh(incident)
    assert api.store.get_snapshot(incident.evidence_ref)[0] == JPEG + b"2"
    assert incident.crop_ref is None


def test_crop_must_be_jpeg(api):
    assert report(api, crop=b"<svg/>").status_code == 422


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
    # zone_restricted_1 is watched by drone1, not drone2.
    assert report(api, video_session_id="drone2", drone_id="drn_02", zone_id="zone_restricted_1").status_code == 422


# --- Contract v1.1: crowding, people count, map point ---------------------------------------------------------


def crowding(**overrides):
    """What ml-workers/worker/publisher.py build_crowding_event sends: no track_id, no bbox."""
    base = detection(
        schema_version="1.1",
        detection_id="crowd_1",
        drone_id="drn_02",
        video_session_id="drone2",
        zone_id="zone_crowd_1",
        type="crowding",
        people_count=8,
        map_point=[0.4, 0.5],
    )
    del base["track_id"], base["bbox"]
    return base | overrides


def report_crowding(api, snapshot=JPEG, **overrides):
    files = {"snapshot": ("frame.jpg", snapshot, "image/jpeg")} if snapshot is not None else None
    return api.post(
        "/v1/detections", data={"detection": json.dumps(crowding(**overrides))}, files=files, headers=WORKER
    )


def test_v1_1_crowding_ingests(api, session):
    r = report_crowding(api)
    assert r.status_code == 201 and r.json()["new_incident"] is True

    incident = session.exec(select(Incident)).one()
    assert (incident.type, incident.track_id, incident.people_count) == ("crowding", None, 8)
    assert (incident.map_x, incident.map_y) == (0.4, 0.5)
    det = session.exec(select(Detection)).one()
    assert (det.schema_version, det.track_id, det.people_count, det.map_x, det.map_y) == ("1.1", None, 8, 0.4, 0.5)
    assert det.payload["map_point"] == [0.4, 0.5]


@pytest.mark.parametrize("map_point", ["absent", None], ids=["absent", "null"])
def test_crowding_without_alignment_ingests(api, session, map_point):
    """The worker sends map_point: null when the session has no alignment; absent is accepted too."""
    body = crowding() | {"map_point": map_point}
    if map_point == "absent":
        del body["map_point"]
    r = api.post("/v1/detections", data={"detection": json.dumps(body)}, headers=WORKER)
    assert r.status_code == 201
    incident = session.exec(select(Incident)).one()
    assert incident.map_x is None and incident.map_y is None


def test_crowding_folds_by_zone_and_shows_latest_count(api, session):
    first = report_crowding(api, people_count=7, confidence=0.9).json()
    # The worker re-sends every 30 s while the zone stays over capacity.
    r = report_crowding(
        api,
        detection_id="crowd_2",
        people_count=11,
        confidence=0.6,
        map_point=[0.45, 0.55],
        captured_at="2026-10-20T12:00:30Z",
        snapshot=JPEG + b"2",
    )
    assert r.status_code == 200 and r.json()["incident_id"] == first["incident_id"]

    incident = session.exec(select(Incident)).one()
    session.refresh(incident)
    assert incident.detection_count == 2
    assert incident.people_count == 11
    assert (incident.map_x, incident.map_y) == (0.45, 0.55)
    assert incident.confidence == 0.9
    # The snapshot matches the count shown, even though it was less confident.
    assert api.store.get_snapshot(incident.evidence_ref)[0] == JPEG + b"2"


def test_late_crowding_detection_does_not_overwrite_latest_count(api, session):
    report_crowding(api, people_count=9)
    report_crowding(
        api, detection_id="crowd_2", people_count=3, map_point=[0.9, 0.9], captured_at="2026-10-20T11:59:40Z"
    )
    incident = session.exec(select(Incident)).one()
    session.refresh(incident)
    assert incident.people_count == 9 and (incident.map_x, incident.map_y) == (0.4, 0.5)
    assert incident.first_captured_at.isoformat() == "2026-10-20T11:59:40+00:00"


def test_crowding_after_window_is_new_incident(api, session):
    report_crowding(api)
    r = report_crowding(api, detection_id="crowd_2", captured_at="2026-10-20T12:01:01Z")
    assert r.status_code == 201 and r.json()["new_incident"] is True


def test_breach_and_crowding_in_one_zone_stay_separate(api, session):
    report(api)
    r = report_crowding(
        api,
        drone_id="drn_01",
        video_session_id="drone1",
        zone_id="zone_restricted_1",
        captured_at="2026-10-20T12:00:05Z",
    )
    assert r.json()["new_incident"] is True
    assert {i.type for i in session.exec(select(Incident))} == {"zone_breach", "crowding"}


def test_v1_1_breach_with_map_point_folds_with_v1_0(api, session):
    """A worker with an alignment sends breaches as 1.1; the same track still folds into one incident."""
    first = report(api).json()
    r = report(
        api, detection_id="det_2", schema_version="1.1", map_point=[0.2, 0.3], captured_at="2026-10-20T12:00:10Z"
    )
    assert r.status_code == 200 and r.json()["incident_id"] == first["incident_id"]
    # A later point-less detection keeps the last known position instead of erasing it.
    report(api, detection_id="det_3", captured_at="2026-10-20T12:00:20Z")

    incident = session.exec(select(Incident)).one()
    session.refresh(incident)
    assert incident.detection_count == 3
    assert (incident.map_x, incident.map_y) == (0.2, 0.3)
    assert incident.people_count is None and incident.track_id == 7


@pytest.mark.parametrize(
    "body",
    [
        crowding(track_id=3),
        {k: v for k, v in crowding().items() if k != "people_count"},
        crowding(people_count=-1),
        crowding(map_point=[1.2, 0.5]),
        crowding(map_point=[0.1, 0.2, 0.3]),
        crowding(type="fight"),
        detection(schema_version="1.1", people_count=4),
        {k: v for k, v in detection(schema_version="1.1").items() if k != "track_id"},
        detection(map_point=[0.1, 0.2]),
        detection(type="crowding", people_count=4),
    ],
    ids=[
        "crowd-with-track",
        "crowd-no-count",
        "negative-count",
        "point-outside-map",
        "point-3d",
        "unknown-type",
        "breach-with-count",
        "breach-no-track",
        "v1.0-with-map-point",
        "v1.0-crowding",
    ],
)
def test_bad_v1_1_detection_is_rejected(api, session, body):
    r = api.post("/v1/detections", data={"detection": json.dumps(body)}, headers=WORKER)
    assert r.status_code == 422
    assert session.exec(select(Incident)).first() is None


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


GEO = {"latitude": 43.6631, "longitude": -79.3955}


def test_v1_2_breach_stores_its_ground_position(api, session, auth):
    r = report(api, schema_version="1.2", map_point=[0.2, 0.3], geo_point=GEO)
    assert r.status_code == 201

    incident = session.exec(select(Incident)).one()
    assert (incident.latitude, incident.longitude) == (43.6631, -79.3955)
    assert (incident.map_x, incident.map_y) == (0.2, 0.3)
    det = session.exec(select(Detection)).one()
    assert (det.schema_version, det.latitude, det.longitude) == ("1.2", 43.6631, -79.3955)
    assert det.payload["geo_point"] == GEO
    [listed] = api.get("/v1/incidents", headers=auth).json()
    assert listed["geo_point"] == GEO


def test_v1_2_crowding_without_pose_ingests(api, session, auth):
    r = report_crowding(api, schema_version="1.2", geo_point=None)
    assert r.status_code == 201
    incident = session.exec(select(Incident)).one()
    assert incident.latitude is None and incident.longitude is None
    [listed] = api.get("/v1/incidents", headers=auth).json()
    assert listed["geo_point"] is None


def test_ground_position_follows_the_latest_capture(api, session):
    report(api, schema_version="1.2", geo_point=GEO)
    later = {"latitude": 43.6632, "longitude": -79.3954}
    report(api, detection_id="det_2", schema_version="1.2", geo_point=later, captured_at="2026-10-20T12:00:10Z")
    # Arrives last but was captured first: doesn't move the pin back.
    earlier = {"latitude": 43.6, "longitude": -79.3}
    report(api, detection_id="det_3", schema_version="1.2", geo_point=earlier, captured_at="2026-10-20T11:59:50Z")
    # No pose: keeps the last known position.
    report(api, detection_id="det_4", captured_at="2026-10-20T12:00:20Z")

    incident = session.exec(select(Incident)).one()
    session.refresh(incident)
    assert incident.detection_count == 4
    assert (incident.latitude, incident.longitude) == (43.6632, -79.3954)


@pytest.mark.parametrize(
    "body",
    [
        detection(schema_version="1.2", geo_point={"latitude": 91, "longitude": 0}),
        detection(schema_version="1.2", geo_point={"latitude": 43.6}),
        detection(schema_version="1.2", geo_point=[43.6, -79.4]),
        detection(schema_version="1.1", geo_point=GEO),
    ],
    ids=["latitude-out-of-range", "no-longitude", "pair-not-object", "v1.1-with-geo-point"],
)
def test_bad_v1_2_detection_is_rejected(api, session, body):
    r = api.post("/v1/detections", data={"detection": json.dumps(body)}, headers=WORKER)
    assert r.status_code == 422
    assert session.exec(select(Incident)).first() is None
