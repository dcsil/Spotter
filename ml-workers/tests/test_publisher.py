import json
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import cv2
import httpx
import jsonschema
import numpy as np
import pytest

from tests.conftest import fake_api
from worker import publisher
from worker.breach import Breach, Track, Zone
from worker.publisher import RETRY_DELAYS_S, Sender, build_event, crop_window, encode_crop, encode_snapshot, send

SCHEMA = json.loads((Path(__file__).resolve().parents[2] / "contracts" / "detection-event.v1.schema.json").read_text())
BREACH = Breach(Zone("zone_restricted_1", [[0, 0], [1, 0], [1, 1]]), Track(7, (10.0, 20.0, 30.0, 90.0), 0.87654))
EVENT = {"detection_id": "det_1", "type": "zone_breach", "zone_id": "z", "track_id": 1}


def event(media_time_s=None):
    return build_event(
        breach=BREACH,
        track_id=2_146_999_999,
        event_id="evt_demo1",
        drone_id="drn_01",
        video_session_id="drone1",
        captured_at=datetime.now(UTC),
        media_time_s=media_time_s,
        model_version="yolo11n-bytetrack",
    )


@pytest.mark.parametrize("media_time_s", [None, 12.3456])
def test_event_matches_api_contract(media_time_s):
    jsonschema.validate(event(media_time_s), SCHEMA)


def test_snapshot_is_a_jpeg():
    assert encode_snapshot(np.zeros((100, 100, 3), dtype=np.uint8), BREACH).startswith(b"\xff\xd8")


def test_crop_is_the_padded_person_scaled_to_200px():
    image = np.zeros((400, 400, 3), np.uint8)
    image[100:180, 100:140] = (0, 0, 255)
    image[:10, :10] = (0, 255, 0)
    breach = Breach(BREACH.zone, Track(1, (100.0, 100.0, 140.0, 180.0), 0.9))
    # Longer side is 80, so padding is 40. The window is clamped to the frame.
    assert crop_window(breach.track.box, 400, 400) == (60, 60, 180, 220)
    jpeg = encode_crop(image, breach)
    assert jpeg.startswith(b"\xff\xd8")
    decoded = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    assert min(decoded.shape[:2]) >= 200
    cy, cx = decoded.shape[0] // 2, decoded.shape[1] // 2
    assert decoded[cy, cx, 2] > 200 and decoded[cy, cx, 1] < 40


def test_crop_clamps_to_the_frame_edge():
    assert crop_window((0.0, 0.0, 10.0, 10.0), 50, 50) == (0, 0, 15, 15)
    image = np.zeros((50, 50, 3), np.uint8)
    image[:10, :10] = (255, 0, 0)
    breach = Breach(BREACH.zone, Track(1, (0.0, 0.0, 10.0, 10.0), 0.9))
    decoded = cv2.imdecode(np.frombuffer(encode_crop(image, breach), np.uint8), cv2.IMREAD_COLOR)
    assert min(decoded.shape[:2]) >= 200


def test_crop_skips_a_degenerate_box():
    breach = Breach(BREACH.zone, Track(1, (10.0, 10.0, 10.0, 40.0), 0.9))
    assert encode_crop(np.zeros((40, 40, 3), np.uint8), breach) is None


def test_crowding_crop_uses_the_clearer_person():
    from worker.crowd import Crowding

    image = np.zeros((200, 400, 3), np.uint8)
    image[20:60, 20:60] = (0, 0, 255)
    image[20:60, 220:260] = (255, 0, 0)
    faint = Track(1, (20.0, 20.0, 60.0, 60.0), 0.2)
    clear = Track(2, (220.0, 20.0, 260.0, 60.0), 0.9)
    jpeg = encode_crop(image, Crowding(BREACH.zone, 2, [faint, clear]))
    decoded = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    cy, cx = decoded.shape[0] // 2, decoded.shape[1] // 2
    assert decoded[cy, cx, 0] > 200 and decoded[cy, cx, 2] < 40


def test_send_posts_the_crop_beside_the_snapshot():
    api, requests = fake_api(201)
    assert send(api, EVENT, b"\xff\xd8frame", b"\xff\xd8crop") is True
    assert b"\xff\xd8frame" in requests[0].content and b"\xff\xd8crop" in requests[0].content
    assert b'name="crop"' in requests[0].content


def test_send_posts_event_and_snapshot_with_worker_key():
    api, requests = fake_api(201)
    api.headers["X-Worker-Key"] = "k"
    assert send(api, EVENT, b"\xff\xd8jpeg") is True
    assert requests[0].headers["x-worker-key"] == "k"
    assert b"det_1" in requests[0].content and b"\xff\xd8jpeg" in requests[0].content


def test_retries_server_and_network_errors_with_same_id():
    api, requests = fake_api(503, httpx.ConnectError("down"), 201)
    assert send(api, EVENT, None) is True
    assert len(requests) == 3 and all(b"det_1" in r.content for r in requests)


def test_gives_up_after_all_retries():
    api, requests = fake_api(*[500] * (len(RETRY_DELAYS_S) + 1))
    assert send(api, EVENT, None) is False
    assert len(requests) == len(RETRY_DELAYS_S) + 1


def test_does_not_retry_rejections():
    api, requests = fake_api(422)
    assert send(api, EVENT, None) is False
    assert len(requests) == 1


def test_sender_sends_everything_before_close_returns(tmp_path):
    api, _ = fake_api(201, *[500] * (len(RETRY_DELAYS_S) + 1))
    log_file = tmp_path / "alerts.jsonl"
    sender = Sender(api, str(log_file))
    sender.submit(EVENT | {"detection_id": "a"}, None)
    sender.submit(EVENT | {"detection_id": "b"}, None)
    sender.close()
    lines = [json.loads(line) for line in log_file.read_text().splitlines()]
    assert [(e["detection_id"], e["sent"]) for e in lines] == [("a", True), ("b", False)]


def test_sender_survives_unexpected_errors(monkeypatch):
    sent = []

    def flaky(api, event, jpeg, crop=None):
        if event["detection_id"] == "a":
            raise RuntimeError("boom")
        sent.append(event["detection_id"])
        return True

    monkeypatch.setattr(publisher, "send", flaky)
    sender = Sender(httpx.Client(base_url="http://api"))
    sender.submit(EVENT | {"detection_id": "a"}, None)
    sender.submit(EVENT | {"detection_id": "b"}, None)
    sender.close(timeout_s=5)
    assert sent == ["b"]


def test_close_gives_up_after_timeout():
    release = threading.Event()
    api = httpx.Client(
        base_url="http://api", transport=httpx.MockTransport(lambda r: release.wait(5) or httpx.Response(201))
    )
    sender = Sender(api)
    sender.submit(EVENT, None)
    started = time.monotonic()
    sender.close(timeout_s=0.2)
    assert time.monotonic() - started < 1
    release.set()


def test_model_version_names_the_weights():
    from worker.detector import model_version

    assert model_version("../data/dronecrowd/topdown.pt") == "topdown-bytetrack"


def test_crowding_event_has_count_and_no_track():
    from worker.crowd import Crowding
    from worker.publisher import build_crowding_event

    crowding = Crowding(BREACH.zone, 2, [BREACH.track, BREACH.track, BREACH.track])
    e = build_crowding_event(
        crowding=crowding,
        event_id="evt",
        drone_id="drn",
        video_session_id="drone2",
        captured_at=datetime.now(UTC),
        media_time_s=None,
        model_version="topdown-bytetrack",
        map_point=[0.4, 0.5],
    )
    assert e["type"] == "crowding" and e["people_count"] == 3 and "track_id" not in e
    assert e["schema_version"] == "1.1" and e["map_point"] == [0.4, 0.5]
    assert encode_snapshot(np.zeros((100, 100, 3), np.uint8), crowding) is not None


def test_breach_without_map_point_stays_v1_0():
    assert event()["schema_version"] == "1.0" and "map_point" not in event()


SCHEMA_1_2 = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "detection-event.v1.2.schema.json").read_text()
)
GEO = {"latitude": 43.6631, "longitude": -79.3955}


@pytest.mark.parametrize("map_point", [None, [0.2, 0.3]])
def test_breach_with_geo_point_is_v1_2(map_point):
    e = build_event(
        breach=BREACH,
        track_id=7,
        event_id="evt_demo1",
        drone_id="drn_01",
        video_session_id="drone1",
        captured_at=datetime.now(UTC),
        media_time_s=None,
        model_version="yolo11n-bytetrack",
        map_point=map_point,
        geo_point=GEO,
    )
    assert e["schema_version"] == "1.2" and e["geo_point"] == GEO
    jsonschema.validate(e, SCHEMA_1_2)


@pytest.mark.parametrize("geo_point", [None, GEO])
def test_crowding_with_and_without_geo_point(geo_point):
    from worker.crowd import Crowding
    from worker.publisher import build_crowding_event

    e = build_crowding_event(
        crowding=Crowding(BREACH.zone, 1, [BREACH.track, BREACH.track]),
        event_id="evt",
        drone_id="drn",
        video_session_id="drone2",
        captured_at=datetime.now(UTC),
        media_time_s=None,
        model_version="topdown-bytetrack",
        geo_point=geo_point,
    )
    assert e["schema_version"] == ("1.2" if geo_point else "1.1")
    assert ("geo_point" in e) == (geo_point is not None)
    if geo_point:
        jsonschema.validate(e, SCHEMA_1_2)
