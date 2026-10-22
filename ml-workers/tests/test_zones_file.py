import json

import pytest

from worker.zones_file import ClipZones


@pytest.fixture
def zones_path(tmp_path):
    square = [[0, 0], [100, 0], [100, 50], [0, 50]]
    data = {
        "width": 200,
        "height": 100,
        "zones": [
            {"id": "z1", "start_s": 0.0, "end_s": 5.0, "polygon_px": square},
            {"id": "z1", "start_s": 5.0, "polygon_px": square},
            {"id": "z2", "start_s": 2.0, "end_s": 3.0, "polygon_px": square},
        ],
    }
    path = tmp_path / "clip.json"
    path.write_text(json.dumps(data))
    return str(path)


def test_ids_are_prefixed_with_the_session(zones_path):
    assert ClipZones(zones_path, "eval-clip").zone_ids == {"eval-clip-z1", "eval-clip-z2"}


def test_polygon_is_converted_to_fractions(zones_path):
    zone = ClipZones(zones_path, "s").active_at(0)[0]
    assert zone.polygon == [[0, 0], [0.5, 0], [0.5, 0.5], [0, 0.5]]


def test_intervals_are_half_open(zones_path):
    clip = ClipZones(zones_path, "s")
    assert [z.id for z in clip.active_at(2.0)] == ["s-z1", "s-z2"]
    assert [z.id for z in clip.active_at(4.99)] == ["s-z1"]
    assert [z.id for z in clip.active_at(5.0)] == ["s-z1"]
    assert [z.id for z in clip.active_at(100)] == ["s-z1"]
    assert [z.id for z in clip.active_at(3.0)] == ["s-z1"]
