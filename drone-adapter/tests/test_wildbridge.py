import json
import math
import socketserver
import threading
import time

import pytest

from adapter.geo import distance_m, heading_to_yaw
from adapter.wildbridge import WildBridge, WildBridgeRejected, state_of, to_spotter

from .conftest import HOME, wait_for

RAW = {
    "droneName": "drone1",
    "heading": -90.0,
    "location": {"latitude": 43.66, "longitude": -79.39, "altitude": 31.2},
    "gimbalAttitude": {"pitch": -89.9, "roll": 0.0, "yaw": 12.0},
    "batteryLevel": 64,
    "satelliteCount": 17,
    "homeLocation": {"latitude": 43.6629, "longitude": -79.3957},
    "waypointReached": True,
    "waypointSeq": 4,
    "flightMode": "VIRTUAL_STICK",
    "isManualOverrideActive": False,
}


def test_telemetry_in_spotter_shape():
    assert to_spotter(RAW) == {
        "latitude": 43.66,
        "longitude": -79.39,
        "altitude_m": 31.2,
        "heading_deg": 270.0,  # DJI yaw -180..180 to compass 0..360
        "gimbal_pitch_deg": -89.9,
        "gimbal_yaw_deg": 12.0,
        "battery_percent": 64,
        "satellites": 17,
        "manual_override": False,
        "flight_mode": "VIRTUAL_STICK",
        "home_latitude": 43.6629,
        "home_longitude": -79.3957,
    }


def test_no_gps_fix_and_bad_values_are_left_out():
    raw = RAW | {
        "location": {"latitude": 0.0, "longitude": 0.0, "altitude": math.nan},
        "homeLocation": {"latitude": math.nan, "longitude": 0.0},
        "batteryLevel": -1,
        "heading": "n/a",
    }
    out = to_spotter(raw)
    for key in ("latitude", "longitude", "altitude_m", "home_latitude", "battery_percent", "heading_deg"):
        assert key not in out


def test_reached_seq_only_when_reached():
    assert state_of(RAW).reached_seq == 4
    assert state_of(RAW | {"waypointReached": False}).reached_seq is None
    assert state_of(None) is None


def test_heading_to_yaw():
    assert [heading_to_yaw(h) for h in (0, 90, 180, 181, 270, 359)] == [0, 90, 180, -179, -90, -1]


def test_distance():
    assert distance_m(*HOME, HOME[0] + 0.001, HOME[1]) == pytest.approx(111.2, abs=0.2)


def test_commands_against_the_simulator(sim, wildbridge):
    assert wildbridge.config()["droneName"] == "drone1"
    seq = wildbridge.goto(HOME[0] + 0.0005, HOME[1], 20, 270, 5)
    assert seq == 1 and sim.drone.target.yaw == -90
    wildbridge.gimbal_pitch(-45)
    assert sim.drone.gimbal_pitch == -45
    assert wait_for(lambda: (s := wildbridge.state()) is not None and s.reached_seq == 1)
    assert wildbridge.state().telemetry["heading_deg"] == pytest.approx(270, abs=4)


def test_rejected_commands_raise(sim, wildbridge):
    sim.drone.manual_override = True
    with pytest.raises(WildBridgeRejected, match="Manual override"):
        wildbridge.goto(*HOME, 20, 0, 5)


def test_telemetry_goes_stale_when_the_link_drops(sim, wildbridge, monkeypatch):
    monkeypatch.setattr("adapter.wildbridge.STALE_AFTER_S", 0.2)
    sim.stop()
    assert wait_for(lambda: wildbridge.state() is None)


# Laith's review, 4: telemetry the adapter can't read must never crash it.


@pytest.mark.parametrize(
    "raw",
    [
        RAW | {"location": None, "gimbalAttitude": "n/a"},
        RAW | {"location": "x", "gimbalAttitude": [1, 2], "homeLocation": 7},
        {"location": {"latitude": "a", "altitude": None}},
        {},
    ],
)
def test_garbled_telemetry_fields_are_left_out(raw):
    out = to_spotter(raw)
    assert "gimbal_pitch_deg" not in out or isinstance(raw.get("gimbalAttitude"), dict)
    assert state_of(raw).telemetry == out


@pytest.mark.parametrize("raw", ["ok", 3, [RAW], None])
def test_telemetry_that_isnt_an_object_has_no_state(raw):
    assert state_of(raw) is None


def test_the_telemetry_reader_skips_lines_that_arent_objects():
    good = {"location": {"latitude": 43.66, "longitude": -79.39, "altitude": 10.0}}
    # The good line first: what follows must not replace it, or the next state() call would crash.
    lines = [json.dumps(good), '"ok"', "42", "[1, 2]", "null", "not json"]
    sent = threading.Event()

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(("\n".join(lines) + "\n").encode())
            self.wfile.flush()
            sent.set()
            time.sleep(1)

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        wb = WildBridge("127.0.0.1", 1, server.server_address[1])
        wb.start_telemetry()
        try:
            assert wait_for(lambda: wb.telemetry() is not None) and sent.wait(2)
            time.sleep(0.2)  # let the reader get through the rest
            assert wb.telemetry() == good and wb.state().telemetry["altitude_m"] == 10.0
        finally:
            wb.stop()
            server.shutdown()


def test_back_to_back_commands_dont_reuse_a_closed_connection(sim, wildbridge):
    # WildBridge (and the simulator) close each connection after one reply without saying so. A client that
    # reuses it fails every other command with "connection reset": the tilt goes through, the goto doesn't.
    for _ in range(50):
        wildbridge.gimbal_pitch(-90)
        wildbridge.goto(HOME[0] + 0.0005, HOME[1], 20, 90, 5)
    assert sim.drone.seq == 50
