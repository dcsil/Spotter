from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError, StatementError

from app.db import utcnow
from app.models import Detection, Incident, IncidentStatus
from app.seed import seed


@pytest.fixture
def zone(session, demo_config):
    seed(session, demo_config)
    return demo_config.zones[0]


def _incident(zone_id: str, **overrides) -> Incident:
    now = utcnow()
    values = {
        "zone_id": zone_id,
        "zone_revision": 1,
        "type": "zone_breach",
        "confidence": 0.9,
        "track_id": 7,
        "first_captured_at": now,
        "last_captured_at": now,
    }
    return Incident(**(values | overrides))


def _detection(incident: Incident, demo_config, **overrides) -> Detection:
    vs = demo_config.video_sessions[0]
    values = {
        "detection_id": "det_1",
        "incident_id": incident.id,
        "schema_version": "1.0",
        "event_id": demo_config.event.id,
        "drone_id": vs.drone_id,
        "video_session_id": vs.id,
        "zone_id": incident.zone_id,
        "type": "zone_breach",
        "confidence": 0.9,
        "track_id": 7,
        "model_version": "yolo11n",
        "captured_at": incident.first_captured_at,
        "inferred_at": incident.first_captured_at + timedelta(milliseconds=400),
        "payload": {"detection_id": "det_1"},
    }
    return Detection(**(values | overrides))


def test_new_incident_defaults(session, zone):
    incident = _incident(zone.id)
    session.add(incident)
    session.commit()
    session.refresh(incident)

    assert incident.status == IncidentStatus.NEW
    assert incident.detection_count == 1
    assert incident.first_seen_at is None


def test_timestamps_round_trip_as_utc(session, zone):
    toronto = timezone(timedelta(hours=-4))
    captured = datetime(2026, 10, 15, 13, 4, 12, 145000, tzinfo=toronto)
    incident = _incident(zone.id, first_captured_at=captured, last_captured_at=captured)
    session.add(incident)
    session.commit()
    session.expire_all()

    stored = session.get(Incident, incident.id)
    assert stored.first_captured_at == captured
    assert stored.first_captured_at.tzinfo == UTC


def test_naive_timestamp_rejected(session, zone):
    session.add(_incident(zone.id, first_captured_at=datetime(2026, 10, 15), last_captured_at=datetime(2026, 10, 15)))
    with pytest.raises(StatementError, match="naive datetime"):
        session.commit()


@pytest.mark.parametrize(
    "overrides",
    [
        {"status": IncidentStatus.DISPATCHED},  # decision without who/when
        {"decided_by": "user_1", "decided_at": utcnow()},  # who/when but still new
        {"dismiss_reason": "false alarm"},  # reason on an undecided incident
        {
            "status": IncidentStatus.DISPATCHED,
            "decided_by": "user_1",
            "decided_at": utcnow(),
            "dismiss_reason": "x",
        },  # reason on a dispatch
        {"confidence": 1.5},
        {"detection_count": 0},
        {"last_captured_at": utcnow() - timedelta(minutes=1)},
        {"track_id": None},  # breach without a track
        {"type": "crowding", "people_count": 5},  # crowd with a track
        {"type": "crowding", "track_id": None},  # crowd without a count
        {"people_count": -1},
        {"map_x": 0.5},  # half a point
        {"map_x": 1.5, "map_y": 0.5},
    ],
)
def test_incident_constraints(session, zone, overrides):
    session.add(_incident(zone.id, **overrides))
    with pytest.raises(IntegrityError):
        session.commit()


def test_crowding_incident_is_valid(session, zone):
    session.add(_incident(zone.id, type="crowding", track_id=None, people_count=9, map_x=0.0, map_y=1.0))
    session.commit()


def test_crowding_detection_shape_enforced(session, zone, demo_config):
    incident = _incident(zone.id, type="crowding", track_id=None, people_count=9)
    session.add(incident)
    session.commit()
    session.add(_detection(incident, demo_config, type="crowding", track_id=None, people_count=None))
    with pytest.raises(IntegrityError):
        session.commit()


def test_empty_site_map_json_is_sql_null(session, zone):
    """None must be stored as SQL NULL, not the JSON literal 'null', so IS NULL queries and migrations see it."""
    import sqlalchemy as sa

    from app.models import VideoSession

    vs = session.get(VideoSession, "drone1")
    vs.map_alignment = vs.site_boundary = vs.site_map_meta = None
    session.commit()
    row = session.execute(
        sa.text(
            "SELECT map_alignment IS NULL, site_boundary IS NULL, site_map_meta IS NULL"
            " FROM videosession WHERE id = 'drone1'"
        )
    ).one()
    assert tuple(row) == (1, 1, 1)


def test_negative_capacity_rejected(session, zone):
    from app.models import EventZone

    session.get(EventZone, zone.id).capacity = -1
    with pytest.raises(IntegrityError):
        session.commit()


def test_zone_needs_a_frame_or_ground_outline(session, zone):
    from app.models import EventZone

    row = session.get(EventZone, zone.id)
    row.geo_polygon = [{"latitude": 1.0, "longitude": 2.0}] * 3
    row.polygon = row.pin_x = row.pin_y = None
    session.commit()  # a map-only zone is fine
    session.refresh(row)
    assert row.polygon is None and len(row.geo_polygon) == 3

    row.geo_polygon = None
    with pytest.raises(IntegrityError):
        session.commit()


def test_dismissed_incident_with_reason_is_valid(session, zone):
    session.add(
        _incident(
            zone.id, status=IncidentStatus.DISMISSED, decided_by="user_1", decided_at=utcnow(), dismiss_reason="staff"
        )
    )
    session.commit()


def test_unknown_zone_rejected(session, zone):
    session.add(_incident("zone_does_not_exist"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_duplicate_detection_id_rejected(session, zone, demo_config):
    incident = _incident(zone.id)
    session.add(incident)
    session.commit()
    session.add(_detection(incident, demo_config))
    session.commit()

    session.add(_detection(incident, demo_config))
    with pytest.raises(IntegrityError):
        session.commit()
