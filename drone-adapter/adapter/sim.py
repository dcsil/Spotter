"""A fake WildBridge: the same HTTP and telemetry protocol, with a drone that flies in a straight line.

Lets the adapter, backend and dashboard be run end to end without a drone. The drone starts hovering 10 m above
its home point. No wind, obstacles or battery drain; only the endpoints the adapter uses.

Usage (from drone-adapter/):  uv run python -m adapter.sim [--lat 43.6629 --lon -79.3957] [--speedup 5]
Then: POST /sim/manualOverride flips the pilot's override switch, as the AUTO/MANUAL toggle in the app does.
"""

import argparse
import json
import logging
import math
import socketserver
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from adapter.geo import EARTH_RADIUS_M, distance_m

log = logging.getLogger("adapter.sim")

CLIMB_MPS = 3.0
YAW_DPS = 60.0
# WildBridge's nose-forward arrival tolerances (DroneController.kt).
ACCEPT_DISTANCE_M, ACCEPT_ALTITUDE_M, ACCEPT_YAW_DEG = 1.5, 0.5, 4.0


def _wrap(deg: float) -> float:
    return (deg + 180) % 360 - 180


@dataclass
class Target:
    lat: float
    lon: float
    alt: float
    yaw: float
    speed: float


class SimDrone:
    def __init__(self, home_lat: float, home_lon: float, name: str = "drone1"):
        self.name, self.home = name, (home_lat, home_lon)
        self.lat, self.lon, self.alt, self.yaw = home_lat, home_lon, 10.0, 0.0
        self.gimbal_pitch = 0.0
        self.target: Target | None = None
        self.seq, self.reached, self.manual_override = 0, False, False
        self.lock = threading.Lock()

    def goto(self, lat: float, lon: float, alt: float, yaw: float, speed: float) -> str:
        with self.lock:
            if self.manual_override:
                return "REJECTED: Manual override active. Deactivate manual override first."
            self.seq += 1
            self.target, self.reached = Target(lat, lon, alt, yaw, speed), False
            return f"WAYPOINT_ACCEPTED seq={self.seq} Latitude={lat}, Longitude={lon}, Altitude={alt}, FinalYaw={yaw}"

    def step(self, dt: float) -> None:
        with self.lock:
            t = self.target
            if t is None or self.manual_override:
                return
            dist = distance_m(self.lat, self.lon, t.lat, t.lon)
            if dist > ACCEPT_DISTANCE_M / 3:
                bearing = math.degrees(
                    math.atan2(
                        math.radians(t.lon - self.lon) * math.cos(math.radians(self.lat)),
                        math.radians(t.lat - self.lat),
                    )
                )
                self.yaw = bearing  # nose forward
                move = min(t.speed * dt, dist)
                self.lat += math.degrees(move * math.cos(math.radians(bearing)) / EARTH_RADIUS_M)
                self.lon += math.degrees(
                    move * math.sin(math.radians(bearing)) / (EARTH_RADIUS_M * math.cos(math.radians(self.lat)))
                )
            else:
                self.yaw += max(-YAW_DPS * dt, min(YAW_DPS * dt, _wrap(t.yaw - self.yaw)))
            self.alt += max(-CLIMB_MPS * dt, min(CLIMB_MPS * dt, t.alt - self.alt))
            if (
                distance_m(self.lat, self.lon, t.lat, t.lon) < ACCEPT_DISTANCE_M
                and abs(t.alt - self.alt) < ACCEPT_ALTITUDE_M
                and abs(_wrap(t.yaw - self.yaw)) < ACCEPT_YAW_DEG
            ):
                self.reached, self.target = True, None

    def telemetry(self) -> dict:
        with self.lock:
            return {
                "droneName": self.name,
                "heading": _wrap(self.yaw),
                "location": {"latitude": self.lat, "longitude": self.lon, "altitude": self.alt},
                "gimbalAttitude": {"pitch": self.gimbal_pitch, "roll": 0.0, "yaw": _wrap(self.yaw)},
                "batteryLevel": 87,
                "satelliteCount": 18,
                "homeLocation": {"latitude": self.home[0], "longitude": self.home[1]},
                "waypointReached": self.reached,
                "waypointSeq": self.seq,
                "flightMode": "VIRTUAL_STICK" if self.target else "GPS_NORMAL",
                "isManualOverrideActive": self.manual_override,
            }


class Simulator:
    """Runs the drone and its two servers on background threads. Port 0 picks a free port."""

    def __init__(
        self,
        drone: SimDrone,
        host: str = "127.0.0.1",
        http_port: int = 8080,
        telemetry_port: int = 8081,
        speedup: float = 1.0,
        telemetry_hz: float = 10.0,
    ):
        self.drone, self._stop = drone, threading.Event()
        self.http = ThreadingHTTPServer((host, http_port), _http_handler(drone))
        self.tcp = _TelemetryServer((host, telemetry_port), drone, telemetry_hz, self._stop)
        self._threads = [
            threading.Thread(target=self.http.serve_forever, daemon=True),
            threading.Thread(target=self.tcp.serve_forever, daemon=True),
            threading.Thread(target=self._fly, args=(speedup,), daemon=True),
        ]

    @property
    def http_port(self) -> int:
        return self.http.server_address[1]

    @property
    def telemetry_port(self) -> int:
        return self.tcp.server_address[1]

    def start(self) -> "Simulator":
        for t in self._threads:
            t.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self.http.shutdown()
        self.tcp.shutdown()
        self.http.server_close()
        self.tcp.server_close()

    def _fly(self, speedup: float) -> None:
        dt = 0.05
        while not self._stop.wait(dt):
            self.drone.step(dt * speedup)


def _http_handler(drone: SimDrone) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        # Like WildBridge: an HTTP/1.1 reply with no "Connection: close", then the connection is closed anyway.
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            log.debug(fmt, *args)

        def _reply(self, text: str, code: int = 200) -> None:
            body = text.encode()
            self.send_response(code)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            # Over Wi-Fi the close reaches the adapter a moment after the reply, in time for its next command.
            time.sleep(0.005)
            self.close_connection = True

        def do_GET(self):
            if self.path == "/config":
                self._reply(
                    json.dumps({"droneName": drone.name, "httpPort": 8080, "telemetryPort": 8081, "videoMode": "whip"})
                )
            else:
                self._reply("Use POST for commands.")

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            if self.path == "/send/gotoWaypointNoseForward":
                parts = body.split(",")
                if len(parts) < 5:
                    return self._reply("Invalid input. Expected format: lat,lon,alt,yaw,maxSpeed")
                self._reply(drone.goto(*(float(p) for p in parts[:5])))
            elif self.path == "/send/gimbal/pitch":
                with drone.lock:
                    drone.gimbal_pitch = float(body.split(",")[1])
                self._reply(f"Received: pitch: {drone.gimbal_pitch}")
            elif self.path == "/send/abortAll":
                with drone.lock:
                    drone.target = None
                self._reply("Received: abortAll")
            elif self.path == "/send/deactivateManualOverride":
                with drone.lock:
                    drone.manual_override = False
                self._reply("Manual override deactivated. Autonomous commands are now allowed.")
            elif self.path == "/sim/manualOverride":
                with drone.lock:
                    drone.manual_override, drone.target = True, None
                self._reply("Manual override active (simulated pilot takeover)")
            else:
                self._reply(f"Unknown command {self.path}", 404)

    return Handler


class _TelemetryServer(socketserver.ThreadingTCPServer):
    daemon_threads = allow_reuse_address = True

    def __init__(self, address, drone: SimDrone, hz: float, stop: threading.Event):
        self.drone, self.period, self.stop_event = drone, 1 / hz, stop

        class Handler(socketserver.BaseRequestHandler):
            def handle(handler):
                while not self.stop_event.wait(self.period):
                    try:
                        handler.request.sendall((json.dumps(self.drone.telemetry()) + "\n").encode())
                    except OSError:
                        return

        super().__init__(address, Handler)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lat", type=float, default=43.6629, help="home point latitude")
    ap.add_argument("--lon", type=float, default=-79.3957, help="home point longitude")
    ap.add_argument("--name", default="drone1", help="drone name, as set in the WildBridge app")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--http-port", type=int, default=8080)
    ap.add_argument("--telemetry-port", type=int, default=8081)
    ap.add_argument("--speedup", type=float, default=1.0, help="fly this many times faster than real time")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sim = Simulator(
        SimDrone(args.lat, args.lon, args.name), args.host, args.http_port, args.telemetry_port, args.speedup
    ).start()
    log.info(
        "fake WildBridge %r: http %s:%d, telemetry %s:%d",
        args.name,
        args.host,
        sim.http_port,
        args.host,
        sim.telemetry_port,
    )
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        sim.stop()


if __name__ == "__main__":
    main()
