import contextlib

import httpx
import numpy as np

from worker.breach import BreachRule, Track, Zone
from worker.camera import Pose
from worker.crowd import CrowdRule
from worker.pose import Seen
from worker.publisher import annotate
from worker.zone_feed import ZoneFeed, ZoneSet, apply_zones

LAT, LON = 43.6629, -79.3957
M_LAT, M_LON = 1 / 111_195, 1 / (111_195 * 0.7234)  # degrees per metre here
W, H = 1000, 1000
SPAN_M = 50.0  # ground width of the frame for a camera 40 m up looking straight down (64 deg, the Mini 4 Pro)


def seen(yaw=0.0, lat=LAT, lon=LON):
    return Seen(Pose(lat, lon, 40.0, yaw, -90.0), 64.0)


def square(north_m=0.0, east_m=0.0, half_m=5.0):
    """A ground zone `half_m` around a spot north/east of the drone, as (lat, lon) corners."""
    c_lat, c_lon = LAT + north_m * M_LAT, LON + east_m * M_LON
    return [
        (c_lat + dy * half_m * M_LAT, c_lon + dx * half_m * M_LON) for dx, dy in [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    ]


def zone(geo=None, polygon=None, revision=1, zone_id="z"):
    return Zone(zone_id, polygon, geo, revision)


def feet_track(x, y, track_id=1):
    """A person whose feet are at fractions (x, y) of the frame."""
    return Track(track_id, (x * W - 10, y * H - 100, x * W + 10, y * H), 0.9)


def test_ground_zone_contains_people_standing_in_it():
    z = zone(square(north_m=0))
    assert z.contains((0.5, 0.5), seen(), W, H) is True
    # Straight down with north up: 20 m to the east is outside a 5 m zone, and is right of the centre.
    assert z.contains((0.5 + 20 / SPAN_M, 0.5), seen(), W, H) is False


def test_ground_zone_stays_put_while_the_drone_turns():
    z = zone(square(north_m=15))  # 15 m north of the drone: the top of the frame while facing north
    person = (0.5, 0.5 - 15 / SPAN_M)
    assert z.contains(person, seen(yaw=0), W, H) is True
    # Turned to face east, north is now the left of the frame: the same frame spot is no longer in the zone ...
    assert z.contains(person, seen(yaw=90), W, H) is False
    # ... and the same ground is now found at the left of the frame.
    assert z.contains((0.5 - 15 / SPAN_M, 0.5), seen(yaw=90), W, H) is True


def test_ground_zone_stays_put_while_the_drone_moves():
    z = zone(square(north_m=0))
    moved = seen(lat=LAT + 15 * M_LAT)  # 15 m north: the zone is now 15 m south of the drone
    assert z.contains((0.5, 0.5), moved, W, H) is False
    assert z.contains((0.5, 0.5 + 15 / SPAN_M), moved, W, H) is True


def test_a_ground_zone_with_no_pose_is_not_watched_but_a_frame_zone_still_is():
    assert zone(square()).contains((0.5, 0.5), None, W, H) is None
    frame = zone(polygon=[[0, 0], [1, 0], [1, 1], [0, 1]])
    assert frame.contains((0.5, 0.5), None, W, H) is True
    assert frame.contains((0.5, 0.5), seen(), W, H) is True


def test_the_horizon_is_not_in_a_ground_zone():
    looking_out = Seen(Pose(LAT, LON, 40.0, 0.0, 0.0), 64.0)
    assert zone(square()).contains((0.5, 0.5), looking_out, W, H) is False


def test_breach_rule_uses_the_ground_zone_and_a_new_outline_applies_at_once():
    rule = BreachRule([zone(square(north_m=0))], required_frames=1, hold_s=0)
    [breach] = rule.update([feet_track(0.5, 0.5)], W, H, 0, seen())
    assert breach.zone.id == "z"
    # An edited zone replaces the old one and starts fresh.
    rule.forget({"z"})
    rule.zones = [zone(square(north_m=30), revision=2)]
    assert rule.update([feet_track(0.5, 0.5)], W, H, 1, seen()) == []


def test_crowd_rule_counts_people_standing_on_the_ground_zone():
    z = zone(square(north_m=0))
    rule = CrowdRule({"z": 2}, hold_s=0)
    [alert] = rule.update(
        [z],
        [feet_track(0.5, 0.5, 1), feet_track(0.51, 0.5, 2), feet_track(0.49, 0.5, 3), feet_track(0.9, 0.5, 4)],
        W,
        H,
        0,
        seen(),
    )
    assert len(alert.people) == 3


def test_a_ground_zone_without_a_pose_raises_no_crowd_alert():
    rule = CrowdRule({"z": 1}, hold_s=0)
    assert rule.update([zone(square())], [feet_track(0.5, 0.5, 1), feet_track(0.5, 0.5, 2)], W, H, 0, None) == []


def blank():
    return np.zeros((H, W, 3), dtype=np.uint8)


def red_pixels(image):
    return int(((image[:, :, 2] == 255) & (image[:, :, 1] == 0) & (image[:, :, 0] == 0)).sum())


def test_snapshot_outline_follows_the_ground_zone_as_the_drone_turns():
    z = zone(square(north_m=15))

    class FakeAlert:
        zone = z
        track = feet_track(0.9, 0.9)

    north = annotate(blank(), FakeAlert, seen(yaw=0))
    east = annotate(blank(), FakeAlert, seen(yaw=90))
    assert red_pixels(north) > 0 and red_pixels(east) > 0
    # Facing north the zone is in the top half; facing east it is to the left.
    assert red_pixels(north[: H // 2]) > red_pixels(north[H // 2 :])
    assert red_pixels(east[:, : W // 2]) > red_pixels(east[:, W // 2 :])


def test_snapshot_without_a_pose_draws_the_frame_outline_as_before():
    z = zone(polygon=[[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]])

    class FakeAlert:
        zone = z
        track = feet_track(0.5, 0.5)

    assert red_pixels(annotate(blank(), FakeAlert)) > 0
    # A ground-only zone with no pose draws no outline rather than a wrong one.
    zone_ground = zone(square())

    class GroundOnly:
        zone = zone_ground
        track = feet_track(0.5, 0.5)

    assert red_pixels(annotate(blank(), GroundOnly, None)) == 0


class Rules:
    def __init__(self):
        self.forgotten = set()
        self.zones = []
        self.capacities = {}

    def forget(self, ids):
        self.forgotten |= set(ids)


def test_apply_zones_forgets_only_what_changed():
    a, b = zone(square(), zone_id="a"), zone(square(30), zone_id="b")
    before = ZoneSet([a, b], {"b": 5})
    after = ZoneSet([a, zone(square(40), revision=2, zone_id="b"), zone(square(50), zone_id="c")], {"b": 5, "c": 9})
    breach, crowd = Rules(), Rules()
    assert apply_zones(before, after, breach, crowd) == {"b", "c"}
    assert breach.forgotten == crowd.forgotten == {"b", "c"}
    assert [z.id for z in breach.zones] == ["a"]
    assert crowd.capacities == {"b": 5, "c": 9}


def test_apply_zones_does_nothing_when_nothing_changed():
    s = ZoneSet([zone(square())], {})
    breach, crowd = Rules(), Rules()
    assert apply_zones(s, ZoneSet([zone(square())], {}), breach, crowd) == set()
    assert breach.forgotten == set() and crowd.zones == []


def test_a_removed_zone_is_forgotten():
    breach, crowd = Rules(), Rules()
    assert apply_zones(ZoneSet([zone(square())], {}), ZoneSet([], {}), breach, crowd) == {"z"}


def assignment(*zones):
    return {"zones": list(zones)}


def api_zone(zone_id, revision=1, capacity=None, geo=True):
    return {
        "id": zone_id,
        "polygon": None if geo else [[0, 0], [1, 0], [1, 1]],
        "geo_polygon": [{"latitude": la, "longitude": lo} for la, lo in square()] if geo else None,
        "revision": revision,
        "capacity": capacity,
    }


def test_zone_feed_picks_up_changes_and_keeps_the_last_zones_when_the_api_fails():
    bodies = [assignment(api_zone("a")), assignment(api_zone("a"), api_zone("b", capacity=3)), 503]
    calls = []

    def handler(request):
        calls.append(request.url.path)
        body = bodies[len(calls) - 1]
        return httpx.Response(body) if isinstance(body, int) else httpx.Response(200, json=body)

    api = httpx.Client(base_url="http://api", transport=httpx.MockTransport(handler))
    feed = ZoneFeed(api, "s1", ZoneSet.from_assignment(assignment()))
    feed.poll()
    assert [z.id for z in feed.current().zones] == ["a"]
    feed.poll()
    assert feed.current().capacities == {"b": 3}
    assert feed.current().revisions == {"a": 1, "b": 1}
    assert calls[0] == "/v1/worker/video-sessions/s1"
    with contextlib.suppress(httpx.HTTPStatusError):
        feed.poll()
    assert [z.id for z in feed.current().zones] == ["a", "b"]
    # A geo zone arrives as (lat, lon) tuples.
    assert feed.current().zones[0].geo_polygon[0] == square()[0]
