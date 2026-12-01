import httpx
import pytest

from worker.camera import _metres
from worker.pose import STALE_AFTER_S, PoseFeed, Seen

TELEMETRY = {
    "latitude": 43.6629,
    "longitude": -79.3957,
    "altitude_m": 40.0,
    "heading_deg": 10.0,
    "gimbal_yaw_deg": 0.0,
    "gimbal_pitch_deg": -90.0,
    "battery_percent": 80,
}


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def feed(*bodies):
    """A PoseFeed whose Nth poll gets bodies[N]: a JSON body, or a status code."""
    requests = []

    def handler(request):
        requests.append(request)
        body = bodies[len(requests) - 1]
        return httpx.Response(body) if isinstance(body, int) else httpx.Response(200, json=body)

    clock = Clock()
    api = httpx.Client(base_url="http://api", transport=httpx.MockTransport(handler))
    return PoseFeed(api, "drone1", clock=clock), clock, requests


def test_polls_the_session_pose():
    pose_feed, _, requests = feed({"telemetry": TELEMETRY, "camera_hfov_deg": 69.7})
    pose_feed.poll()
    assert requests[0].url.path == "/v1/worker/video-sessions/drone1/pose"
    seen = pose_feed.current()
    assert seen.hfov_deg == 69.7
    assert (seen.pose.altitude_m, seen.pose.yaw_deg, seen.pose.pitch_deg) == (40.0, 0.0, -90.0)


def test_nothing_before_the_first_poll():
    pose_feed, _, _ = feed()
    assert pose_feed.current() is None


def test_stale_pose_is_dropped():
    pose_feed, clock, _ = feed({"telemetry": TELEMETRY, "camera_hfov_deg": 69.7})
    pose_feed.poll()
    clock.now += STALE_AFTER_S - 0.1
    assert pose_feed.current() is not None
    clock.now += 0.2
    assert pose_feed.current() is None


@pytest.mark.parametrize(
    "body",
    [
        {"telemetry": None, "camera_hfov_deg": 69.7},
        {"telemetry": TELEMETRY, "camera_hfov_deg": None},
        {"telemetry": {k: v for k, v in TELEMETRY.items() if k != "gimbal_pitch_deg"}, "camera_hfov_deg": 69.7},
    ],
    ids=["drone-offline", "model-not-configured", "no-gimbal"],
)
def test_no_usable_pose(body):
    pose_feed, _, _ = feed({"telemetry": TELEMETRY, "camera_hfov_deg": 69.7}, body)
    pose_feed.poll()
    pose_feed.poll()
    assert pose_feed.current() is None


def test_api_error_keeps_the_last_pose_until_it_goes_stale():
    pose_feed, clock, _ = feed({"telemetry": TELEMETRY, "camera_hfov_deg": 69.7}, 503)
    pose_feed.poll()
    with pytest.raises(httpx.HTTPStatusError):
        pose_feed.poll()
    assert pose_feed.current() is not None
    clock.now += STALE_AFTER_S
    assert pose_feed.current() is None


def test_geo_point_of_the_frame_centre_is_under_a_straight_down_drone():
    pose_feed, _, _ = feed({"telemetry": TELEMETRY, "camera_hfov_deg": 69.7})
    pose_feed.poll()
    geo = pose_feed.current().geo_point((0.5, 0.5), 1920, 1080)
    east, north = _metres(43.6629, -79.3957, geo["latitude"], geo["longitude"])
    assert abs(east) < 0.05 and abs(north) < 0.05


def test_geo_point_uses_the_frame_shape():
    # Same pose, same top-centre point: a taller frame sees further ahead.
    pose_feed, _, _ = feed({"telemetry": TELEMETRY, "camera_hfov_deg": 69.7})
    pose_feed.poll()
    seen: Seen = pose_feed.current()
    wide, square = seen.geo_point((0.5, 0.0), 1920, 1080), seen.geo_point((0.5, 0.0), 1080, 1080)
    assert square["latitude"] > wide["latitude"] > 43.6629


def test_no_geo_point_above_the_horizon():
    level = TELEMETRY | {"gimbal_pitch_deg": 0.0}
    pose_feed, _, _ = feed({"telemetry": level, "camera_hfov_deg": 69.7})
    pose_feed.poll()
    assert pose_feed.current().geo_point((0.5, 0.1), 1920, 1080) is None
