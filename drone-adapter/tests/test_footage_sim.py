import json
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from adapter.agent import Agent, Limits
from adapter.backend import Task
from adapter.footage_sim import (
    FootageDrone,
    FootageSimulator,
    Video,
    WhipRelay,
    card,
    frame_size,
    load_site,
    make_sink,
    parse_srt,
    reachable_candidates,
    stamp_clock,
    whip_url,
)
from adapter.geo import distance_m
from adapter.wildbridge import WildBridge

from .conftest import FakeBackend, wait_for

HOME = (43.607246, -79.695702)
W, H = 64, 36


def srt(rows):
    """A DJI-style .SRT, one cue per frame at (lat, lon, rel_alt)."""
    return "\n".join(
        f'{i}\n00:00:00,{i:03d} --> 00:00:00,{i + 1:03d}\n<font size="28">FrameCnt: {i}, DiffTime: 33ms\n'
        f"2026-11-28 19:25:26.214\n[iso: 1260] [shutter: 1/30.0] [fnum: 1.7] [ev: 0] [color_md: default] "
        f"[focal_len: 24.00] [latitude: {lat}] [longitude: {lon}] [rel_alt: {alt:.3f} abs_alt: 333.675] [ct: 4685] "
        f"</font>\n"
        for i, (lat, lon, alt) in enumerate(rows, start=1)
    )


@pytest.fixture
def site_file(tmp_path):
    footage = tmp_path / "footage"
    footage.mkdir()
    # Station A ~110 m north of home, B ~110 m east; each clip drifts a little, as a hover does.
    a = [(HOME[0] + 0.001 + i * 1e-7, HOME[1], 40.0) for i in range(30)]
    b = [(HOME[0], HOME[1] + 0.00137, 50.0 + i * 0.01) for i in range(30)]
    for name, rows in (("a", a), ("b", b)):
        (footage / f"{name}.MP4").write_bytes(b"not a real clip")
        (footage / f"{name}.SRT").write_text(srt(rows))
    config = {
        "footage_dir": "footage",
        "home": {"latitude": HOME[0], "longitude": HOME[1]},
        "stations": [
            {"id": "st_a", "name": "Station A", "clip": "a.MP4"},
            {"id": "st_b", "name": "Station B", "clip": "b.MP4", "heading_deg": 90},
        ],
    }
    path = tmp_path / "site.json"
    path.write_text(json.dumps(config))
    return path


@pytest.fixture
def site(site_file):
    return load_site(site_file)


class FakeClip:
    """Frames numbered by their first byte, so tests can tell clip frames from cards."""

    opened: list = []  # noqa: RUF012

    def __init__(self, path, width, height):
        self.path, self.n, self.closed = path, 0, False
        self.size = frame_size(width, height)
        FakeClip.opened.append(self)

    def next(self):
        self.n += 1
        return bytes([self.n % 256]) * self.size

    def close(self):
        self.closed = True


def fly_until(drone, condition, dt=0.5, limit=2000):
    for _ in range(limit):
        if condition():
            return True
        drone.step(dt)
    return condition()


def test_parse_srt_reads_gps_and_height_per_frame():
    rows = parse_srt(srt([(43.6, -79.6, 77.0), (43.61, -79.61, 76.5)]))
    assert [(r.latitude, r.longitude, r.altitude_m) for r in rows] == [(43.6, -79.6, 77.0), (43.61, -79.61, 76.5)]


def test_stations_sit_where_their_clip_starts(site):
    a, b = site.stations
    assert (a.latitude, a.longitude, a.altitude_m) == (HOME[0] + 0.001, HOME[1], 40.0)
    assert b.seed() == {
        "id": "st_b",
        "name": "Station B",
        "latitude": HOME[0],
        "longitude": HOME[1] + 0.00137,
        "altitude_m": 50.0,
        "heading_deg": 90.0,
        "gimbal_pitch_deg": -90.0,
    }


def test_a_station_without_its_srt_is_refused(site_file):
    (site_file.parent / "footage" / "b.SRT").unlink()
    with pytest.raises(SystemExit, match=r"st_b: need .*b\.SRT"):
        load_site(site_file)


def test_drone_starts_hovering_at_home_camera_down(site):
    drone = FootageDrone(site)
    t = drone.telemetry()
    assert drone.station_here() is None and drone.destination() is None
    assert t["gimbalAttitude"]["pitch"] == -90 and t["homeLocation"] == {"latitude": HOME[0], "longitude": HOME[1]}
    assert t["batteryLevel"] == 100 and t["satelliteCount"] > 0


def test_flying_to_a_station_then_arriving(site):
    drone, a = FootageDrone(site), site.stations[0]
    drone.goto(a.latitude, a.longitude, a.altitude_m, 0, 10)
    assert drone.station_here() is None
    to, metres = drone.destination()
    assert to == "Station A" and metres == pytest.approx(111, abs=2)
    assert fly_until(drone, lambda: drone.station_here() is not None)
    assert drone.station_here().id == "st_a" and drone.telemetry()["waypointReached"]


def test_on_station_telemetry_follows_the_clip_frame(site):
    drone, b = FootageDrone(site), site.stations[1]
    drone.goto(b.latitude, b.longitude, b.altitude_m, 90, 10)
    fly_until(drone, lambda: drone.station_here() is not None)
    drone.showing("st_b", 29)
    assert drone.telemetry()["location"]["altitude"] == pytest.approx(50.29)
    drone.showing("st_b", 30)  # the clip loops
    assert drone.telemetry()["location"]["altitude"] == pytest.approx(50.0)


def test_battery_drains(site):
    now = [0.0]
    drone = FootageDrone(site, clock=lambda: now[0])
    now[0] = 9 * 60
    assert drone.telemetry()["batteryLevel"] == 70
    now[0] = 3 * 3600
    assert drone.telemetry()["batteryLevel"] == 10  # never reads empty


def test_card_draws_text_on_a_dark_frame():
    frame = card(320, 180, ["IN FLIGHT", "TO STATION 2"])
    assert len(frame) == frame_size(320, 180)
    y = frame[: 320 * 180]
    assert y.count(0xEB) > 500 and y.count(0x14) > 320 * 180 // 2
    assert card(320, 180, ["IN FLIGHT"]) != card(320, 180, ["HOVERING"])


def test_clock_stamp_only_changes_the_top_left_corner():
    w, h = 640, 360  # 2x scale: a 150 x 22 box
    frame = bytes([0x60]) * (w * h) + bytes([0x30]) * (w * h // 2)
    stamped = stamp_clock(frame, w, h, "12:34:56.789")
    assert len(stamped) == len(frame) == frame_size(w, h)
    y, u, v = stamped[: w * h], stamped[w * h : w * h * 5 // 4], stamped[w * h * 5 // 4 :]
    changed = {(i % w, i // w) for i in range(w * h) if y[i] != frame[i]}
    assert max(x for x, _ in changed) < w // 4 and max(r for _, r in changed) < h // 8
    assert y.count(0xEB) > 100 and y.count(0x10) > 100  # white text on a dark box
    for plane in (u, v):  # chroma grey in the box only
        changed = [i for i in range(len(plane)) if plane[i] != 0x30]
        assert changed and all(i % (w // 2) < w // 8 and i // (w // 2) < h // 16 for i in changed)
        assert all(plane[i] == 0x80 for i in changed)
    assert stamp_clock(frame, w, h, "12:34:56.789") != stamp_clock(frame, w, h, "12:34:57.789")
    assert len(stamp_clock(frame, w, h)) == len(frame)  # now, by default


def test_make_sink_stamps_frames_only_with_the_clock_on():
    w, h = 640, 360
    frame = bytes([0x60]) * (w * h) + bytes([0x30]) * (w * h // 2)
    sent = []
    make_sink(sent.append, w, h, clock=True)(frame)
    make_sink(sent.append, w, h)(frame)
    assert sent[0] != frame and len(sent[0]) == len(frame)
    assert sent[1] is frame


def test_video_shows_a_card_in_flight_and_the_station_clip_on_arrival(site):
    FakeClip.opened.clear()
    drone, a, b = FootageDrone(site), *site.stations
    sent = []
    video = Video(drone, sent.append, W, H, clip_source=FakeClip)
    hover = video.tick()
    assert video.scene == ("hover",) and hover[: W * H].count(0xEB) > 0

    drone.goto(a.latitude, a.longitude, a.altitude_m, 0, 10)
    video.tick()
    assert video.scene == ("flight", "Station A") and FakeClip.opened == []

    fly_until(drone, lambda: drone.station_here() is not None)
    frames = [video.tick() for _ in range(3)]
    assert video.scene == ("station", "st_a") and FakeClip.opened[0].path == a.clip
    assert [f[0] for f in frames] == [1, 2, 3]  # clip frames, in order
    assert drone.telemetry()["location"]["latitude"] == pytest.approx(a.rows[2].latitude)

    drone.goto(b.latitude, b.longitude, b.altitude_m, 90, 10)  # sent on to station B
    video.tick()
    assert video.scene == ("flight", "Station B") and FakeClip.opened[0].closed
    fly_until(drone, lambda: drone.station_here() is not None)
    video.tick()
    assert video.scene == ("station", "st_b") and FakeClip.opened[1].path == b.clip
    assert len(sent) == 7


def test_video_holds_the_last_frame_while_a_clip_starts(site):
    class SlowClip(FakeClip):
        """No frame on the first call, as while ffmpeg starts."""

        def __init__(self, *args):
            super().__init__(*args)
            self.ready = False

        def next(self):
            if not self.ready:
                self.ready = True
                return None
            return super().next()

    drone, a = FootageDrone(site), site.stations[0]
    video = Video(drone, lambda f: None, W, H, clip_source=SlowClip)
    drone.goto(a.latitude, a.longitude, a.altitude_m, 0, 10)
    flying = video.tick()
    fly_until(drone, lambda: drone.station_here() is not None)
    assert video.tick() == flying  # decoder not ready: the in-flight card stays up
    assert video.tick()[0] == 1


def test_cancel_mid_flight_shows_hovering_not_at_a_station(site):
    drone, a = FootageDrone(site), site.stations[0]
    video = Video(drone, lambda f: None, W, H, clip_source=FakeClip)
    drone.goto(a.latitude, a.longitude, a.altitude_m, 0, 10)
    drone.step(2)
    drone.target = None  # what /send/abortAll does
    video.tick()
    assert video.scene == ("hover",) and video._card_lines()[1] == "NOT AT A STATION"


def test_the_adapter_flies_the_footage_drone_to_a_station(site):
    """The real adapter and WildBridge client, against the footage simulator."""
    drone, connected = FootageDrone(site), []
    sim = FootageSimulator(
        drone, http_port=0, telemetry_port=0, speedup=50, telemetry_hz=50, on_connect=connected.append
    )
    sim.start()
    wb = WildBridge("127.0.0.1", sim.http_port, sim.telemetry_port)
    wb.start_telemetry()
    try:
        assert wait_for(lambda: wb.state() is not None)
        assert connected == ["127.0.0.1"]  # video starts when the adapter connects, as with WildBridge
        b = site.stations[1]
        backend = FakeBackend()
        backend.task = Task("t1", "pending", b.latitude, b.longitude, b.altitude_m, b.heading_deg, b.gimbal_pitch_deg)
        agent = Agent(backend, wb, Limits(max_distance_from_home_m=500))
        assert wait_for(lambda: (agent.step(), backend.statuses() == ["accepted", "arrived"])[1], timeout=10)
        assert drone.station_here().id == "st_b"
        at = wb.state().telemetry
        assert distance_m(at["latitude"], at["longitude"], b.latitude, b.longitude) < 1
    finally:
        wb.stop()
        sim.stop()


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_clip_source_decodes_a_real_clip_on_a_loop(tmp_path):
    from adapter.footage_sim import ClipSource

    clip = tmp_path / "c.mp4"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=128x72:rate=10", "-t", "1", str(clip)],
        check=True,
    )
    source = ClipSource(clip, W, H)
    try:
        frames = []
        deadline = time.monotonic() + 10
        while len(frames) < 25 and time.monotonic() < deadline:  # 2.5 times through a 10-frame clip
            if (f := source.next()) is not None:
                frames.append(f)
            else:
                time.sleep(0.01)
        assert len(frames) == 25 and all(len(f) == frame_size(W, H) for f in frames)
        assert frames[0] == frames[10] == frames[20] and frames[0] != frames[5]
    finally:
        source.close()


def test_whip_url_is_the_app_setting_or_whoever_connected():
    assert whip_url(None, "10.0.0.5", "drone1") == "http://10.0.0.5:8889/drone1/whip"
    assert whip_url("", "10.0.0.5", " ") == "http://10.0.0.5:8889/drone1/whip"
    assert whip_url("http://192.168.1.20/", "10.0.0.5", "drone2") == "http://192.168.1.20:8889/drone2/whip"
    assert whip_url("media.local:9000", "10.0.0.5", "drone1") == "http://media.local:9000/drone1/whip"


ANSWER = (
    "v=0\r\no=- 1 1 IN IP4 0.0.0.0\r\na=ice-ufrag:abc\r\n"
    "a=candidate:111 1 udp 2130706431 172.19.0.2 8189 typ host\r\n"
    "a=candidate:111 2 udp 2130706431 172.19.0.2 8189 typ host\r\n"
    "a=candidate:222 1 udp 2130706431 10.0.0.162 8189 typ host\r\n"
    "a=candidate:222 2 udp 2130706431 10.0.0.162 8189 typ host\r\n"
    "a=end-of-candidates\r\n"
)


def test_candidates_move_to_the_host_the_server_was_reached_on():
    out = reachable_candidates(ANSWER, "127.0.0.1")
    candidates = [line for line in out.split("\r\n") if line.startswith("a=candidate:")]
    assert candidates == [
        "a=candidate:111 1 udp 2130706431 127.0.0.1 8189 typ host",
        "a=candidate:111 2 udp 2130706431 127.0.0.1 8189 typ host",
    ]
    assert "a=ice-ufrag:abc" in out and out.endswith("a=end-of-candidates\r\n")


def test_whip_relay_passes_the_session_through():
    seen = []

    class MediaMTX(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_POST(self):
            seen.append((self.command, self.path, self.rfile.read(int(self.headers["Content-Length"])).decode()))
            body = ANSWER.encode()
            self.send_response(201)
            self.send_header("Content-Type", "application/sdp")
            self.send_header("Location", "/drone1/whip/abc-123")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_DELETE(self):
            seen.append((self.command, self.path, ""))
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), MediaMTX)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    relay = WhipRelay(f"http://127.0.0.1:{server.server_address[1]}")
    try:
        r = httpx.post(relay.url + "/drone1/whip", content="v=0 offer", headers={"Content-Type": "application/sdp"})
        assert r.status_code == 201 and r.headers["location"] == "/drone1/whip/abc-123"
        assert "172.19.0.2" not in r.text and "a=candidate:111 1 udp 2130706431 127.0.0.1 8189 typ host" in r.text
        assert httpx.delete(relay.url + "/drone1/whip/abc-123").status_code == 200
        assert seen == [("POST", "/drone1/whip", "v=0 offer"), ("DELETE", "/drone1/whip/abc-123", "")]
    finally:
        relay.close()
        server.shutdown()
