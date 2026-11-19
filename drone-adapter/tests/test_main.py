import logging

from adapter.main import check_video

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
