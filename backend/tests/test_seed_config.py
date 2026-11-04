import pytest
from pydantic import ValidationError

from app.seed_config import SeedConfig


def _config(**overrides) -> dict:
    base = {
        "event": {"id": "evt_1", "name": "Event"},
        "drones": [{"id": "drn_1", "name": "Drone"}],
        "video_sessions": [{"id": "vs_1", "drone_id": "drn_1", "stream_path": "drone1"}],
        "zones": [
            {
                "id": "zone_1",
                "video_session_id": "vs_1",
                "name": "Gate",
                "type": "restricted",
                "polygon": [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
                "pin": {"x": 0.5, "y": 0.5},
            }
        ],
    }
    return base | overrides


def _zone(**overrides) -> dict:
    return _config()["zones"][0] | overrides


def test_demo_config_is_valid(demo_config):
    assert demo_config.zones, "config/demo-event.json must define at least one zone"


def test_minimal_config_is_valid():
    SeedConfig.model_validate(_config())


@pytest.mark.parametrize(
    "zone",
    [
        _zone(polygon=[[0.1, 0.1], [0.9, 0.1]]),  # fewer than 3 points
        _zone(polygon=[[0.1, 0.1], [1.2, 0.1], [0.5, 0.9]]),  # outside the frame
        _zone(polygon=[[-0.1, 0.1], [0.9, 0.1], [0.5, 0.9]]),
        _zone(polygon=[[0.1, 0.1], [0.5, 0.5], [0.9, 0.9]]),  # collinear, no area
        _zone(polygon=[[0.1, 0.1, 0.3], [0.9, 0.1], [0.5, 0.9]]),  # not a 2D point
        _zone(pin={"x": 1.5, "y": 0.5}),
        _zone(type="crowd"),
        _zone(video_session_id="vs_unknown"),
        _zone(id="bad id with spaces"),
        _zone(extra_field=True),
    ],
)
def test_invalid_zone_rejected(zone):
    with pytest.raises(ValidationError):
        SeedConfig.model_validate(_config(zones=[zone]))


SQUARE = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]


def _with_map(**site_map) -> dict:
    return _config(video_sessions=[{"id": "vs_1", "drone_id": "drn_1", "stream_path": "drone1", "map": site_map}])


def test_site_map_and_capacity_are_valid():
    SeedConfig.model_validate(_with_map(image="/maps/field.svg", frame_points=SQUARE, map_points=SQUARE))
    SeedConfig.model_validate(_with_map(image="/maps/field.png"))  # map without alignment: pins only
    SeedConfig.model_validate(_config(zones=[_zone(capacity=0)]))


@pytest.mark.parametrize(
    "site_map",
    [
        {"image": "javascript:alert(1)"},
        {"image": "https://evil.example/map.svg"},
        {"image": "/maps/../secret.svg"},
        {"image": "/maps/field.html"},
        {"image": "/maps/field.svg", "frame_points": SQUARE},  # alignment needs both sides
        {"image": "/maps/field.svg", "frame_points": SQUARE[:3], "map_points": SQUARE[:3]},
        {
            "image": "/maps/field.svg",
            "frame_points": SQUARE,
            "map_points": [[0.1, 0.1], [0.5, 0.5], [0.9, 0.9], [0.1, 0.9]],
        },
        {"image": "/maps/field.svg", "frame_points": SQUARE, "map_points": [[1.1, 0.1], *SQUARE[1:]]},
    ],
    ids=["js-url", "remote-url", "traversal", "not-an-image", "one-sided", "3-points", "collinear", "outside"],
)
def test_invalid_site_map_rejected(site_map):
    with pytest.raises(ValidationError):
        SeedConfig.model_validate(_with_map(**site_map))


def test_negative_capacity_rejected():
    with pytest.raises(ValidationError):
        SeedConfig.model_validate(_config(zones=[_zone(capacity=-1)]))


def test_unknown_drone_rejected():
    with pytest.raises(ValidationError, match="unknown drone"):
        SeedConfig.model_validate(_config(video_sessions=[{"id": "vs_1", "drone_id": "nope", "stream_path": "d"}]))


def test_duplicate_ids_rejected():
    with pytest.raises(ValidationError, match="duplicate zone ids"):
        SeedConfig.model_validate(_config(zones=[_zone(), _zone()]))


def test_duplicate_stream_paths_rejected():
    sessions = [
        {"id": "vs_1", "drone_id": "drn_1", "stream_path": "drone1"},
        {"id": "vs_2", "drone_id": "drn_1", "stream_path": "drone1"},
    ]
    with pytest.raises(ValidationError, match="duplicate stream paths"):
        SeedConfig.model_validate(_config(video_sessions=sessions))
