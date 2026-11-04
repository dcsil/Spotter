import json

import pytest

URL = "/v1/events/evt_demo1/video-sessions/drone1"
JPEG = b"\xff\xd8jpeg"
SQUARE = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
ALIGNMENT = {"frame_points": SQUARE, "map_points": SQUARE}
WORKER = {"X-Worker-Key": "worker-key"}


@pytest.fixture(autouse=True)
def no_seeded_map(api, session):
    """These tests cover a session with nothing but uploads; the seed's static fallback for drone1 is tested below."""
    from app.models import VideoSession

    vs = session.get(VideoSession, "drone1")
    vs.map_image = vs.map_alignment = None
    session.commit()


def drone1(api, auth):
    sessions = api.get("/v1/events/evt_demo1", headers=auth).json()["video_sessions"]
    return next(vs for vs in sessions if vs["id"] == "drone1")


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

    assert drone1(api, auth)["map"] == {"boundary": SQUARE}
    assert api.store.get_snapshot("site-maps/evt_demo1/drone1.jpg")[0] == JPEG


def test_upload_replaces_previous_map(api, auth):
    put(api, auth, alignment=ALIGNMENT)
    put(api, auth, image=JPEG + b"2", boundary=SQUARE[:3])
    assert api.get(f"{URL}/map-image", headers=auth).content == JPEG + b"2"
    assert drone1(api, auth)["map"]["boundary"] == SQUARE[:3]
    assert api.get("/v1/worker/video-sessions/drone1", headers=WORKER).json()["map"] is None


def test_worker_assignment_gets_alignment(api, auth):
    assert api.get("/v1/worker/video-sessions/drone1", headers=WORKER).json()["map"] is None
    put(api, auth, alignment=ALIGNMENT)
    assert api.get("/v1/worker/video-sessions/drone1", headers=WORKER).json()["map"] == ALIGNMENT


def test_no_map_yet(api, auth):
    assert api.get(f"{URL}/map-image", headers=auth).status_code == 404
    assert drone1(api, auth)["map"] is None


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


# --- Upload vs the seed's static fallback (#35) -------------------------------------------------------------


def test_upload_replaces_static_fallback_and_seeded_alignment(api, auth, session, demo_config):
    from app.seed import seed

    seed(session, demo_config)  # puts back drone1's static map and config landmarks
    assert drone1(api, auth)["map"] == {"image": "/maps/field.svg"}
    assert api.get("/v1/worker/video-sessions/drone1", headers=WORKER).json()["map"] is not None

    uploaded = {"frame_points": SQUARE, "map_points": [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]]}
    put(api, auth, alignment=uploaded)
    assert drone1(api, auth)["map"] == {"boundary": SQUARE}
    assert api.get("/v1/worker/video-sessions/drone1", headers=WORKER).json()["map"] == uploaded


def test_reseed_never_overwrites_an_upload(api, auth, session, demo_config):
    """The API container seeds on every start, so a restart must keep the uploaded map and alignment."""
    from app.seed import seed

    put(api, auth, alignment=ALIGNMENT)
    session.expire_all()  # the real seed runs in a fresh session at API start
    seed(session, demo_config)
    assert drone1(api, auth)["map"] == {"boundary": SQUARE}
    assert api.get("/v1/worker/video-sessions/drone1", headers=WORKER).json()["map"] == ALIGNMENT

    put(api, auth)  # an upload without alignment: no dots until one is uploaded, even after a reseed
    session.expire_all()
    seed(session, demo_config)
    assert api.get("/v1/worker/video-sessions/drone1", headers=WORKER).json()["map"] is None
