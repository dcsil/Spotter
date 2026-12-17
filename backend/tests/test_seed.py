from sqlmodel import select

from app.models import Drone, Event, EventZone, VideoSession, ZoneType
from app.seed import seed


def test_seed_loads_demo_event_and_zones(session, demo_config):
    stats = seed(session, demo_config)

    assert stats["event created"] == 1
    assert session.get(Event, demo_config.event.id).name == demo_config.event.name
    assert len(session.exec(select(Drone)).all()) == len(demo_config.drones)
    assert len(session.exec(select(VideoSession)).all()) == len(demo_config.video_sessions)
    zones = session.exec(select(EventZone)).all()
    assert {z.id for z in zones} == {z.id for z in demo_config.zones}
    assert all(z.revision == 1 and z.event_id == demo_config.event.id for z in zones)


def test_seed_has_site_map_and_alignment_for_each_drone(session, demo_config):
    seed(session, demo_config)
    sessions = session.exec(select(VideoSession)).all()
    assert len({vs.drone_id for vs in sessions}) == 2
    for vs in sessions:
        assert vs.map_image.startswith("/maps/")
        assert len(vs.map_alignment["frame_points"]) == 4 and len(vs.map_alignment["map_points"]) == 4
    assert any(z.capacity for z in session.exec(select(EventZone)))


def test_changed_capacity_is_updated(session, demo_config):
    seed(session, demo_config)
    crowd = next(z for z in demo_config.zones if z.capacity is not None)
    zones = [z.model_copy(update={"capacity": 10}) if z.id == crowd.id else z for z in demo_config.zones]
    assert seed(session, demo_config.model_copy(update={"zones": zones}))["zone updated"] == 1
    assert session.get(EventZone, crowd.id).capacity == 10


def test_seed_is_idempotent(session, demo_config):
    seed(session, demo_config)
    stats = seed(session, demo_config)

    assert set(stats) == {
        "event unchanged",
        "drone unchanged",
        "video session unchanged",
        "zone unchanged",
        "station unchanged",
    }
    assert len(session.exec(select(EventZone)).all()) == len(demo_config.zones)
    assert all(z.revision == 1 for z in session.exec(select(EventZone)))


def test_changed_zone_is_updated_and_revision_bumped(session, demo_config):
    seed(session, demo_config)
    original = demo_config.zones[0]
    moved = original.model_copy(update={"polygon": [(0.0, 0.0), (0.5, 0.0), (0.5, 0.5)], "type": ZoneType.MONITOR})
    changed = demo_config.model_copy(update={"zones": [moved, *demo_config.zones[1:]]})

    stats = seed(session, changed)

    zone = session.get(EventZone, original.id)
    session.refresh(zone)
    assert stats["zone updated"] == 1
    assert zone.revision == 2
    assert zone.type == ZoneType.MONITOR
    assert zone.polygon == [[0.0, 0.0], [0.5, 0.0], [0.5, 0.5]]


def test_zones_removed_from_config_are_kept(session, demo_config):
    """Incidents may reference old zones, so the seed never deletes."""
    seed(session, demo_config)
    extra = demo_config.zones[0].model_copy(update={"id": "zone_extra"})
    seed(session, demo_config.model_copy(update={"zones": [*demo_config.zones, extra]}))

    seed(session, demo_config)

    assert session.get(EventZone, "zone_extra") is not None
