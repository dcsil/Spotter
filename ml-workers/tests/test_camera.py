import math
import random

import pytest

from worker.camera import MAX_RANGE_M, Camera, Pose, _metres, to_frame, to_ground

HOME = (43.6629, -79.3957)
CAM = Camera(hfov_deg=70.0, aspect=16 / 9)
HALF_W = math.tan(math.radians(35))


def pose(alt=50.0, yaw=0.0, pitch=-90.0):
    return Pose(*HOME, altitude_m=alt, yaw_deg=yaw, pitch_deg=pitch)


def offset_m(latlon):
    """(east, north) metres from the drone."""
    return _metres(*HOME, *latlon)


def test_straight_down_centre_is_under_the_drone():
    east, north = offset_m(to_ground(pose(), CAM, (0.5, 0.5)))
    assert abs(east) < 0.01 and abs(north) < 0.01


def test_straight_down_facing_north():
    # Top of the frame is ahead (north), right is east.
    east, north = offset_m(to_ground(pose(), CAM, (0.5, 0.0)))
    assert north == pytest.approx(50 * HALF_W / CAM.aspect, abs=0.05) and abs(east) < 0.05
    east, north = offset_m(to_ground(pose(), CAM, (1.0, 0.5)))
    assert east == pytest.approx(50 * HALF_W, abs=0.05) and abs(north) < 0.05


def test_yawed_east_turns_the_frame():
    east, north = offset_m(to_ground(pose(yaw=90), CAM, (0.5, 0.0)))
    assert east == pytest.approx(50 * HALF_W / CAM.aspect, abs=0.05) and abs(north) < 0.05
    # Right of the frame is now south.
    east, north = offset_m(to_ground(pose(yaw=90), CAM, (1.0, 0.5)))
    assert north == pytest.approx(-50 * HALF_W, abs=0.05) and abs(east) < 0.05


def test_tilted_45_centre_is_altitude_ahead():
    east, north = offset_m(to_ground(pose(alt=30, pitch=-45), CAM, (0.5, 0.5)))
    assert north == pytest.approx(30, abs=0.05) and abs(east) < 0.05
    # Lower in the frame is nearer the drone.
    _, nearer = offset_m(to_ground(pose(alt=30, pitch=-45), CAM, (0.5, 0.9)))
    assert 0 < nearer < 30


def test_at_or_above_the_horizon_is_nothing():
    level = pose(pitch=0)
    assert to_ground(level, CAM, (0.5, 0.5)) is None
    assert to_ground(level, CAM, (0.5, 0.2)) is None
    assert to_ground(level, CAM, (0.5, 0.9)) is not None
    # Shallow tilt: the top of the frame is sky.
    assert to_ground(pose(pitch=-10), CAM, (0.5, 0.0)) is None


def test_too_far_out_is_nothing():
    # 0.3 degrees down from 10 m meets the ground about 1.9 km out.
    assert to_ground(pose(alt=10, pitch=-0.3), CAM, (0.5, 0.5)) is None
    assert to_ground(pose(alt=10, pitch=-1), CAM, (0.5, 0.5)) is not None  # about 570 m
    assert MAX_RANGE_M == 1000


def test_on_the_ground_is_nothing():
    assert to_ground(pose(alt=0), CAM, (0.5, 0.5)) is None


def test_behind_the_camera_is_not_in_the_frame():
    lat, lon = to_ground(pose(pitch=-30), CAM, (0.5, 0.5))
    behind = (2 * HOME[0] - lat, lon)
    assert to_frame(pose(pitch=-30), CAM, *behind) is None


def test_round_trip():
    rng = random.Random(7)
    for _ in range(500):
        # Tilted at least 25 degrees down, so the whole 70 x 43 degree frame is ground.
        p = Pose(43 + rng.random(), -79 + rng.random(), rng.uniform(5, 120), rng.uniform(0, 360), rng.uniform(-90, -25))
        point = (rng.random(), rng.random())
        ground = to_ground(p, CAM, point)
        assert ground is not None
        x, y = to_frame(p, CAM, *ground)
        assert x == pytest.approx(point[0], abs=1e-6) and y == pytest.approx(point[1], abs=1e-6)


def test_pose_from_telemetry_prefers_gimbal_yaw():
    t = {"latitude": 43.6, "longitude": -79.4, "altitude_m": 40, "heading_deg": 10, "gimbal_pitch_deg": -60}
    assert Pose.from_telemetry(t).yaw_deg == 10
    assert Pose.from_telemetry(t | {"gimbal_yaw_deg": -170}).yaw_deg == 190


@pytest.mark.parametrize("missing", ["latitude", "longitude", "altitude_m", "gimbal_pitch_deg"])
def test_pose_from_telemetry_needs_position_and_tilt(missing):
    t = {"latitude": 43.6, "longitude": -79.4, "altitude_m": 40, "heading_deg": 10, "gimbal_pitch_deg": -60}
    del t[missing]
    assert Pose.from_telemetry(t) is None


def test_pose_from_telemetry_needs_a_yaw():
    t = {"latitude": 43.6, "longitude": -79.4, "altitude_m": 40, "gimbal_pitch_deg": -60}
    assert Pose.from_telemetry(t) is None


def test_null_gimbal_yaw_falls_back_to_the_heading():
    # The API sends every telemetry field, so a missing gimbal yaw arrives as null, not absent.
    t = {"latitude": 43.6, "longitude": -79.4, "altitude_m": 40, "heading_deg": 10, "gimbal_pitch_deg": -60}
    assert Pose.from_telemetry(t | {"gimbal_yaw_deg": None}).yaw_deg == 10
