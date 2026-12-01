import logging

import httpx
import pytest

from adapter.main import check_video, step_safely

REGISTRATION = {
    "drone_id": "drn_01",
    "video": {
        "video_session_id": "drone1",
        "stream_path": "drone1",
        "whip_url": "http://192.168.1.20:8889/drone1/whip",
        "rtsp_url": "rtsp://192.168.1.20:8554/drone1",
    },
    "heartbeat_interval_s": 1.0,
}


def test_matching_name_only_says_where_video_goes(caplog):
    with caplog.at_level(logging.INFO):
        check_video(REGISTRATION, "drone1")
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert "set WHIP server to 192.168.1.20:8889" in caplog.text


def test_name_mismatch_says_what_to_set_in_the_app(caplog):
    check_video(REGISTRATION, "Mini4")
    assert "set Drone Name to 'drone1' in the app" in caplog.text


def test_no_video_session_is_a_warning(caplog):
    check_video(REGISTRATION | {"video": None}, "drone1")
    assert "has no video session" in caplog.text


class Failing:
    def __init__(self, error):
        self.error = error

    def step(self):
        raise self.error


def status_error(code, text):
    request = httpx.Request("POST", "http://api/v1/agent/drones/drn_01/heartbeat")
    return httpx.HTTPStatusError("x", request=request, response=httpx.Response(code, text=text, request=request))


@pytest.mark.parametrize(
    "error",
    [
        ValueError("Expecting value: line 1 column 1"),  # a Wi-Fi login page instead of JSON
        KeyError("task"),
        httpx.ConnectError("no route"),
        status_error(500, "oops"),
    ],
)
def test_a_failed_step_never_stops_the_loop(error, caplog):
    registered = []
    step_safely(Failing(error), lambda: registered.append(1))
    assert registered == [] and "heartbeat" in caplog.text


def test_a_drone_the_api_forgot_is_registered_again():
    registered = []
    step_safely(Failing(status_error(404, '{"detail":"Drone not registered"}')), lambda: registered.append(1))
    assert registered == [1]


def test_registering_again_can_fail_too(caplog):
    def register():
        raise httpx.ConnectError("no route")

    step_safely(Failing(status_error(404, '{"detail":"Drone not registered"}')), register)
    assert "registering again failed" in caplog.text
