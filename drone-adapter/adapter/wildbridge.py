"""WildBridge (github.com/WildDrone/WildBridge, MIT) runs on the DJI controller or its phone and exposes the drone:

- HTTP :8080: commands, CSV bodies, plain-text replies ("WAYPOINT_ACCEPTED seq=3", "REJECTED: ...")
- TCP :8081: one JSON line of telemetry per update, up to 20 Hz

Connecting to the telemetry port also starts its video: WebRTC over WHIP to http://<our IP>:8889/<drone name>/whip,
unless a WHIP server is set in the app.
"""

import json
import logging
import math
import re
import socket
import threading
import time

import httpx

from adapter.drone import CommandRejected, DroneState
from adapter.geo import heading_to_yaw

log = logging.getLogger(__name__)

# Telemetry older than this means the link to the controller is down.
STALE_AFTER_S = 3.0


class WildBridgeRejected(CommandRejected):
    """WildBridge refused the command, e.g. manual override is on."""


class WildBridge:
    def __init__(self, host: str, http_port: int = 8080, telemetry_port: int = 8081, timeout: float = 5):
        self.host, self.telemetry_port = host, telemetry_port
        # No keep-alive: WildBridge closes every connection after one reply without saying so, and a reused one
        # fails the next command with "connection reset".
        self._http = httpx.Client(
            base_url=f"http://{host}:{http_port}", timeout=timeout, limits=httpx.Limits(max_keepalive_connections=0)
        )
        self._latest: dict | None = None
        self._latest_at = 0.0
        self._lock = threading.Lock()
        self._stop = threading.Event()

    # --- commands ---

    def config(self) -> dict:
        return self._http.get("/config").raise_for_status().json()

    def _post(self, path: str, body: str = "") -> str:
        text = self._http.post(path, content=body).raise_for_status().text
        if text.startswith("REJECTED"):
            raise WildBridgeRejected(text.removeprefix("REJECTED:").strip())
        return text

    def goto(self, lat: float, lon: float, alt_m: float, heading_deg: float, max_speed_mps: float) -> int:
        """Fly nose-first to the point, then turn to the heading. Returns the seq telemetry reports on arrival.

        Nose-first rather than WildBridge's hold-heading mode: the drone faces where it is going, which is where
        its obstacle sensors and the pilot's view are best, and it accepts arrival within 1.5 m instead of 0.5 m.
        """
        body = f"{lat},{lon},{alt_m},{heading_to_yaw(heading_deg)},{max_speed_mps}"
        reply = self._post("/send/gotoWaypointNoseForward", body)
        match = re.search(r"seq=(\d+)", reply)
        if match is None:
            raise WildBridgeRejected(f"unexpected reply: {reply}")
        return int(match.group(1))

    def gimbal_pitch(self, pitch_deg: float) -> None:
        # roll,pitch,yaw; this endpoint applies only the pitch.
        self._post("/send/gimbal/pitch", f"0,{pitch_deg},0")

    def abort(self) -> None:
        """Stop any flight WildBridge is running; the drone hovers where it is."""
        self._post("/send/abortAll")

    # --- telemetry ---

    def start_telemetry(self) -> None:
        threading.Thread(target=self._read_telemetry, name="wildbridge-telemetry", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def state(self) -> DroneState | None:
        return state_of(self.telemetry())

    def telemetry(self) -> dict | None:
        """Latest raw telemetry, or None if there's none or it's stale."""
        with self._lock:
            fresh = self._latest is not None and time.monotonic() - self._latest_at < STALE_AFTER_S
            return self._latest if fresh else None

    def _read_telemetry(self) -> None:
        while not self._stop.is_set():
            try:
                with socket.create_connection((self.host, self.telemetry_port), timeout=5) as sock:
                    log.info("telemetry connected to %s:%d", self.host, self.telemetry_port)
                    buffer = b""
                    while not self._stop.is_set():
                        chunk = sock.recv(65536)
                        if not chunk:
                            break
                        buffer += chunk
                        *lines, buffer = buffer.split(b"\n")
                        for line in lines:
                            try:
                                data = json.loads(line)
                            except ValueError:
                                continue
                            if not isinstance(data, dict):
                                continue
                            with self._lock:
                                self._latest, self._latest_at = data, time.monotonic()
            except OSError as e:
                log.warning("telemetry unavailable (%s), retrying", e)
            self._stop.wait(1)


def _number(value) -> float | None:
    return float(value) if isinstance(value, int | float) and math.isfinite(value) else None


def _point(data) -> tuple[float, float] | None:
    """(lat, lon), or None for no fix: DJI reports 0,0 or NaN before it has one."""
    if not isinstance(data, dict):
        return None
    lat, lon = _number(data.get("latitude")), _number(data.get("longitude"))
    if lat is None or lon is None or (lat == 0 and lon == 0) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def to_spotter(raw: dict) -> dict:
    """WildBridge telemetry in the Core API's shape. Leaves out what the drone didn't report, or reported garbled."""
    out: dict = {}
    if point := _point(raw.get("location")):
        out["latitude"], out["longitude"] = point
    if (alt := _number(_dict(raw.get("location")).get("altitude"))) is not None:
        out["altitude_m"] = alt
    if (heading := _number(raw.get("heading"))) is not None:
        out["heading_deg"] = heading % 360
    gimbal = _dict(raw.get("gimbalAttitude"))
    if (pitch := _number(gimbal.get("pitch"))) is not None:
        out["gimbal_pitch_deg"] = pitch
    if (gyaw := _number(gimbal.get("yaw"))) is not None:
        out["gimbal_yaw_deg"] = gyaw
    if (battery := _number(raw.get("batteryLevel"))) is not None and 0 <= battery <= 100:
        out["battery_percent"] = int(battery)
    if (sats := _number(raw.get("satelliteCount"))) is not None and sats >= 0:
        out["satellites"] = int(sats)
    if isinstance(raw.get("isManualOverrideActive"), bool):
        out["manual_override"] = raw["isManualOverrideActive"]
    if isinstance(raw.get("flightMode"), str):
        out["flight_mode"] = raw["flightMode"][:64]
    if home := _point(raw.get("homeLocation")):
        out["home_latitude"], out["home_longitude"] = home
    return out


def state_of(raw: dict | None) -> DroneState | None:
    if not isinstance(raw, dict):
        return None
    reached = raw.get("waypointReached") is True and isinstance(raw.get("waypointSeq"), int)
    return DroneState(telemetry=to_spotter(raw), reached_seq=raw["waypointSeq"] if reached else None)
