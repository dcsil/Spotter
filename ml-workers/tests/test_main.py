import httpx
import pytest

from tests.conftest import fake_api
from worker.config import Settings
from worker.main import load_assignment, load_settings, uses_drone_pose


@pytest.mark.parametrize("status", [401, 403, 404])
def test_refused_assignment_stops_the_worker(status):
    api, _ = fake_api(status)
    with pytest.raises(SystemExit, match=str(status)):
        load_assignment(api, "drone1")


def test_assignment_retries_until_api_is_up():
    api, requests = fake_api(503, httpx.ConnectError("down"), 200)
    assert load_assignment(api, "drone1")["event_id"] == "evt"
    assert [r.url.path for r in requests] == ["/v1/worker/video-sessions/drone1"] * 3


def test_bad_settings_are_one_line(monkeypatch):
    monkeypatch.delenv("WORKER_API_KEY", raising=False)
    monkeypatch.setenv("FRAME_STRIDE", "0")
    monkeypatch.chdir("/")  # no .env files
    with pytest.raises(SystemExit, match=r"bad settings: .*WORKER_API_KEY.*FRAME_STRIDE"):
        load_settings()


@pytest.mark.parametrize(
    ("source", "setting", "expected"),
    [
        ("rtsp://localhost:8554/drone1", None, True),
        ("../data/footage/okutama.mp4", None, False),
        ("rtsp://localhost:8554/drone1", False, False),  # a clip replayed through MediaMTX
        ("../data/footage/okutama.mp4", True, True),
    ],
)
def test_drone_pose_is_for_live_streams_unless_set(source, setting, expected):
    settings = Settings(
        video_source_url=source, core_api_url="http://api", worker_api_key="k", use_drone_pose=setting, _env_file=None
    )
    assert uses_drone_pose(settings) is expected
