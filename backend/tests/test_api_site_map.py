import json

import pytest

URL = "/v1/events/evt_demo1/video-sessions/drone1"
JPEG = b"\xff\xd8jpeg"
SQUARE = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
ALIGNMENT = {"frame_points": SQUARE, "map_points": SQUARE}
WORKER = {"X-Worker-Key": "worker-key"}


def put(api, auth, *, image=JPEG, boundary=SQUARE, url=URL, **extra):
    data = {"boundary": json.dumps(boundary)} | {k: json.dumps(v) for k, v in extra.items()}
    return api.put(f"{url}/site-map", headers=auth, data=data, files={"image": ("frame.jpg", image, "image/jpeg")})


def test_upload_then_read_back(api, auth):
    meta = {"reference_at_s": 12.5, "frame_cnt": 375, "width": 1920, "height": 1080}
    r = put(api, auth, meta=meta, alignment=ALIGNMENT)
    assert r.status_code == 200 and r.json() == {"boundary": SQUARE}

    image = api.get(f"{URL}/map-image", headers=auth)
    assert image.status_code == 200 and image.content == JPEG
    assert image.headers["content-type"] == "image/jpeg"

    [vs] = api.get("/v1/events/evt_demo1", headers=auth).json()["video_sessions"]
    assert vs["map"] == {"boundary": SQUARE}
    assert api.store.get_snapshot("site-maps/evt_demo1/drone1.jpg")[0] == JPEG


def test_upload_replaces_previous_map(api, auth):
    put(api, auth, alignment=ALIGNMENT)
    put(api, auth, image=JPEG + b"2", boundary=SQUARE[:3])
    assert api.get(f"{URL}/map-image", headers=auth).content == JPEG + b"2"
    assert api.get("/v1/events/evt_demo1", headers=auth).json()["video_sessions"][0]["map"]["boundary"] == SQUARE[:3]
    assert api.get("/v1/worker/video-sessions/drone1", headers=WORKER).json()["map"] is None


def test_worker_assignment_gets_alignment(api, auth):
    assert api.get("/v1/worker/video-sessions/drone1", headers=WORKER).json()["map"] is None
    put(api, auth, alignment=ALIGNMENT)
    assert api.get("/v1/worker/video-sessions/drone1", headers=WORKER).json()["map"] == ALIGNMENT


def test_no_map_yet(api, auth):
    assert api.get(f"{URL}/map-image", headers=auth).status_code == 404
    assert api.get("/v1/events/evt_demo1", headers=auth).json()["video_sessions"][0]["map"] is None


@pytest.mark.parametrize(
    "boundary",
    [SQUARE[:2], [[0.1, 0.1], [1.5, 0.1], [0.9, 0.9]], [[0.1], [0.5, 0.5], [0.9, 0.9]], "nope"],
)
def test_bad_boundary(api, auth, boundary):
    assert put(api, auth, boundary=boundary).status_code == 422
    assert api.get(f"{URL}/map-image", headers=auth).status_code == 404


def test_bad_alignment(api, auth):
    assert put(api, auth, alignment={"frame_points": SQUARE, "map_points": SQUARE[:3]}).status_code == 422


def test_image_must_be_jpeg(api, auth):
    assert put(api, auth, image=b"<svg/>").status_code == 422


def test_image_size_limit(api, auth, monkeypatch):
    monkeypatch.setattr("app.events.routes.MAX_SITE_MAP_BYTES", 4)
    assert put(api, auth).status_code == 413


def test_unknown_session_or_event(api, auth):
    assert put(api, auth, url="/v1/events/evt_demo1/video-sessions/nope").status_code == 404
    assert put(api, auth, url="/v1/events/evt_other/video-sessions/drone1").status_code == 404
    assert api.get("/v1/events/evt_other/video-sessions/drone1/map-image", headers=auth).status_code == 404


def test_requires_supervisor(api):
    assert api.put(f"{URL}/site-map", data={"boundary": "[]"}).status_code == 401
    assert api.get(f"{URL}/map-image").status_code == 401
