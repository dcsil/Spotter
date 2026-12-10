"""A fake WildBridge that streams real drone footage: one clip per watch station, an "in flight" card in between.

Speaks the same HTTP and telemetry protocol as adapter.sim (and WildBridge), so the adapter can't tell it from a
phone. The drone starts hovering above its home point. Sent to a station, it flies there in a straight line; the
video shows a card while it flies, and the station's clip once it arrives. On station, telemetry follows the clip's
DJI .SRT frame by frame (GPS and height above takeoff). The rest is estimated: camera straight down unless told
otherwise, heading as commanded, battery draining at a typical Mini 4 Pro rate.

Video works as in the real app: it starts when the adapter connects to the telemetry port, and goes over WebRTC
(WHIP) to http://<WHIP server or that machine>:8889/<drone name>/whip, i.e. MediaMTX, where the ML worker reads it.

Usage (from drone-adapter/, with MediaMTX running and the replay service stopped, as it also publishes drone1):
  uv run python -m adapter.footage_sim footage/walmart.json [--speedup 3] [--clock]
  uv run python -m adapter.footage_sim footage/walmart.json --print-stations   # stations for the Core API
"""

import argparse
import json
import logging
import os
import queue
import re
import shutil
import socketserver
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

from adapter.geo import distance_m
from adapter.sim import SimDrone, _http_handler

log = logging.getLogger("adapter.footage_sim")

# On a station when this close to it, hovering with no flight going on.
STATION_RADIUS_M, STATION_ALTITUDE_M = 3.0, 2.0
# A Mini 4 Pro hovers for about 30 minutes on a battery.
BATTERY_DRAIN_PER_S, BATTERY_FLOOR = 100 / (30 * 60), 10.0
CARD_REFRESH_S = 1.0

_CUE = re.compile(
    r"\[latitude:\s*(?P<lat>-?[\d.]+)\]\s*\[longitude:\s*(?P<lon>-?[\d.]+)\]\s*\[rel_alt:\s*(?P<alt>-?[\d.]+)"
)


@dataclass(frozen=True)
class SrtRow:
    latitude: float
    longitude: float
    altitude_m: float  # above takeoff


def parse_srt(text: str) -> list[SrtRow]:
    """One row per video frame, from a DJI .SRT (cues carry [latitude: ..] [longitude: ..] [rel_alt: ..])."""
    return [SrtRow(float(m["lat"]), float(m["lon"]), float(m["alt"])) for m in _CUE.finditer(text)]


@dataclass(frozen=True)
class Station:
    id: str
    name: str
    clip: Path
    rows: list[SrtRow]
    heading_deg: float = 0.0
    gimbal_pitch_deg: float = -90.0

    @property
    def latitude(self) -> float:
        return self.rows[0].latitude

    @property
    def longitude(self) -> float:
        return self.rows[0].longitude

    @property
    def altitude_m(self) -> float:
        return self.rows[0].altitude_m

    def seed(self) -> dict:
        """As the Core API takes a watch station (seed config or PUT /v1/events/{id}/stations/{id})."""
        return {
            "id": self.id,
            "name": self.name,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "altitude_m": round(self.altitude_m, 1),
            "heading_deg": self.heading_deg,
            "gimbal_pitch_deg": self.gimbal_pitch_deg,
        }


@dataclass(frozen=True)
class Site:
    home: tuple[float, float]
    stations: list[Station]


def load_site(path: Path) -> Site:
    """The site file: home point and stations, each a clip in footage_dir with its .SRT next to it."""
    config = json.loads(path.read_text())
    footage = (path.parent / config["footage_dir"]).resolve()
    stations = []
    for s in config["stations"]:
        clip = footage / s["clip"]
        srt = clip.with_suffix(".SRT")
        if not clip.is_file() or not srt.is_file():
            raise SystemExit(f"station {s['id']}: need {clip} and {srt}")
        rows = parse_srt(srt.read_text(errors="replace"))
        if not rows:
            raise SystemExit(f"station {s['id']}: no GPS in {srt}")
        stations.append(
            Station(
                s["id"],
                s["name"],
                clip,
                rows,
                float(s.get("heading_deg", 0.0)),
                float(s.get("gimbal_pitch_deg", -90.0)),
            )
        )
    return Site((config["home"]["latitude"], config["home"]["longitude"]), stations)


class FootageDrone(SimDrone):
    """The simulator's drone, plus where it is relative to the stations and the clip frame being shown."""

    def __init__(self, site: Site, name: str = "drone1", clock=time.monotonic):
        super().__init__(*site.home, name=name)
        self.site, self.clock = site, clock
        self.gimbal_pitch = -90.0  # straight down until told otherwise
        self._frame: tuple[str, int] | None = None  # (station id, frame index) on screen
        self._started = clock()

    def station_here(self) -> Station | None:
        """The station the drone is hovering at, or None while flying or elsewhere."""
        with self.lock:
            if self.target is not None:
                return None
            lat, lon, alt = self.lat, self.lon, self.alt
        for s in self.site.stations:
            if (
                distance_m(lat, lon, s.latitude, s.longitude) <= STATION_RADIUS_M
                and abs(alt - s.altitude_m) <= STATION_ALTITUDE_M
            ):
                return s
        return None

    def destination(self) -> tuple[str, float] | None:
        """(where to, metres to go) while flying."""
        with self.lock:
            t = self.target
            if t is None:
                return None
            lat, lon = self.lat, self.lon
        names = [s.name for s in self.site.stations if distance_m(t.lat, t.lon, s.latitude, s.longitude) <= 5]
        return (names[0] if names else "WAYPOINT"), distance_m(lat, lon, t.lat, t.lon)

    def showing(self, station_id: str | None, frame: int = 0) -> None:
        """The video loop's report of the clip frame on screen, so telemetry follows the clip's .SRT."""
        with self.lock:
            self._frame = (station_id, frame) if station_id else None

    def telemetry(self) -> dict:
        t = super().telemetry()
        with self.lock:
            on_screen = self._frame
        station = self.station_here()
        if station and on_screen and on_screen[0] == station.id:
            row = station.rows[on_screen[1] % len(station.rows)]
            t["location"] = {"latitude": row.latitude, "longitude": row.longitude, "altitude": row.altitude_m}
        t["batteryLevel"] = round(max(BATTERY_FLOOR, 100 - BATTERY_DRAIN_PER_S * (self.clock() - self._started)))
        t["satelliteCount"] = 19
        return t


class FootageSimulator:
    """The drone, WildBridge's HTTP commands and its telemetry stream, on background threads (port 0: any free).

    Like WildBridge, video starts when something connects to the telemetry port: on_connect gets its IP.
    """

    def __init__(
        self,
        drone: FootageDrone,
        host: str = "127.0.0.1",
        http_port: int = 8080,
        telemetry_port: int = 8081,
        speedup: float = 1.0,
        telemetry_hz: float = 10.0,
        on_connect=None,
    ):
        self.drone, self._stop, self.speedup = drone, threading.Event(), speedup
        self.http = ThreadingHTTPServer((host, http_port), _http_handler(drone))
        period, stop = 1 / telemetry_hz, self._stop

        class Telemetry(socketserver.BaseRequestHandler):
            def handle(handler):
                if on_connect:
                    on_connect(handler.client_address[0])
                while not stop.wait(period):
                    try:
                        handler.request.sendall((json.dumps(drone.telemetry()) + "\n").encode())
                    except OSError:
                        return

        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self.tcp = socketserver.ThreadingTCPServer((host, telemetry_port), Telemetry)
        self.tcp.daemon_threads = True

    @property
    def http_port(self) -> int:
        return self.http.server_address[1]

    @property
    def telemetry_port(self) -> int:
        return self.tcp.server_address[1]

    def start(self) -> "FootageSimulator":
        for target in (self.http.serve_forever, self.tcp.serve_forever, self._fly):
            threading.Thread(target=target, daemon=True).start()
        return self

    def stop(self) -> None:
        self._stop.set()
        for server in (self.http, self.tcp):
            server.shutdown()
            server.server_close()

    def _fly(self) -> None:
        dt = 0.05
        while not self._stop.wait(dt):
            self.drone.step(dt * self.speedup)


# --- video ---

_GLYPHS = {
    "A": ".###.|#...#|#...#|#####|#...#|#...#|#...#",
    "B": "####.|#...#|#...#|####.|#...#|#...#|####.",
    "C": ".###.|#...#|#....|#....|#....|#...#|.###.",
    "D": "####.|#...#|#...#|#...#|#...#|#...#|####.",
    "E": "#####|#....|#....|####.|#....|#....|#####",
    "F": "#####|#....|#....|####.|#....|#....|#....",
    "G": ".###.|#...#|#....|#.###|#...#|#...#|.###.",
    "H": "#...#|#...#|#...#|#####|#...#|#...#|#...#",
    "I": ".###.|..#..|..#..|..#..|..#..|..#..|.###.",
    "J": "..###|...#.|...#.|...#.|...#.|#..#.|.##..",
    "K": "#...#|#..#.|#.#..|##...|#.#..|#..#.|#...#",
    "L": "#....|#....|#....|#....|#....|#....|#####",
    "M": "#...#|##.##|#.#.#|#.#.#|#...#|#...#|#...#",
    "N": "#...#|##..#|#.#.#|#..##|#...#|#...#|#...#",
    "O": ".###.|#...#|#...#|#...#|#...#|#...#|.###.",
    "P": "####.|#...#|#...#|####.|#....|#....|#....",
    "Q": ".###.|#...#|#...#|#...#|#.#.#|#..#.|.##.#",
    "R": "####.|#...#|#...#|####.|#.#..|#..#.|#...#",
    "S": ".####|#....|#....|.###.|....#|....#|####.",
    "T": "#####|..#..|..#..|..#..|..#..|..#..|..#..",
    "U": "#...#|#...#|#...#|#...#|#...#|#...#|.###.",
    "V": "#...#|#...#|#...#|#...#|#...#|.#.#.|..#..",
    "W": "#...#|#...#|#...#|#.#.#|#.#.#|##.##|#...#",
    "X": "#...#|#...#|.#.#.|..#..|.#.#.|#...#|#...#",
    "Y": "#...#|#...#|.#.#.|..#..|..#..|..#..|..#..",
    "Z": "#####|....#|...#.|..#..|.#...|#....|#####",
    "0": ".###.|#...#|#..##|#.#.#|##..#|#...#|.###.",
    "1": "..#..|.##..|..#..|..#..|..#..|..#..|.###.",
    "2": ".###.|#...#|....#|...#.|..#..|.#...|#####",
    "3": "####.|....#|....#|.###.|....#|....#|####.",
    "4": "...#.|..##.|.#.#.|#..#.|#####|...#.|...#.",
    "5": "#####|#....|####.|....#|....#|#...#|.###.",
    "6": ".###.|#....|#....|####.|#...#|#...#|.###.",
    "7": "#####|....#|...#.|..#..|.#...|.#...|.#...",
    "8": ".###.|#...#|#...#|.###.|#...#|#...#|.###.",
    "9": ".###.|#...#|#...#|.####|....#|....#|.###.",
    " ": ".....|.....|.....|.....|.....|.....|.....",
    "-": ".....|.....|.....|.###.|.....|.....|.....",
    ".": ".....|.....|.....|.....|.....|.##..|.##..",
    ":": ".....|.##..|.##..|.....|.##..|.##..|.....",
    "%": "##...|##..#|...#.|..#..|.#...|#..##|...##",
    ">": "#....|.#...|..#..|...#.|..#..|.#...|#....",
}


def card(width: int, height: int, lines: list[str]) -> bytes:
    """A dark yuv420p frame with lines of large white text, centred. Unknown characters draw as spaces."""
    y = bytearray(b"\x14" * (width * height))
    scale = max(1, min(width // 160, height // 60))
    sizes = [scale * 2 if i == 0 else scale for i in range(len(lines))]  # first line twice the size
    total = sum(8 * s for s in sizes)
    top = (height - total) // 2
    for line, s in zip(lines, sizes, strict=True):
        text = line.upper()[: max(1, width // (6 * s))]
        left = (width - len(text) * 6 * s) // 2
        for i, ch in enumerate(text):
            for r, row in enumerate(_GLYPHS.get(ch, _GLYPHS[" "]).split("|")):
                for c, bit in enumerate(row):
                    if bit != "#":
                        continue
                    x0 = left + (i * 6 + c) * s
                    for dy in range(s):
                        start = (top + r * s + dy) * width + x0
                        y[start : start + s] = b"\xeb" * s
        top += 8 * s
    chroma = b"\x80" * (2 * (width // 2) * (height // 2))
    return bytes(y) + chroma


def stamp_clock(frame: bytes, width: int, height: int, text: str | None = None) -> bytes:
    """The yuv420p frame with the local time (HH:MM:SS.mmm) in white on a dark box in its top-left corner.

    Next to a clock on the dashboard, one screenshot shows the delay from here to the screen.
    """
    text = text or datetime.now().strftime("%H:%M:%S.%f")[:-3]
    s = max(1, height // 180)
    pad = 2 * s
    text = text[: max(0, (width - 2 * pad + s) // (6 * s))]
    # Even sides, so the box covers whole chroma samples.
    box_w = min(width, (len(text) * 6 * s - s + 2 * pad + 1) // 2 * 2)
    box_h = min(height, (7 * s + 2 * pad + 1) // 2 * 2)
    out = bytearray(frame)
    for row in range(box_h):
        out[row * width : row * width + box_w] = b"\x10" * box_w
    for i, ch in enumerate(text):
        for r, glyph_row in enumerate(_GLYPHS.get(ch, _GLYPHS[" "]).split("|")):
            for c, bit in enumerate(glyph_row):
                if bit != "#":
                    continue
                x0 = pad + (i * 6 + c) * s
                for dy in range(s):
                    start = (pad + r * s + dy) * width + x0
                    out[start : start + s] = b"\xeb" * s
    cw = width // 2
    for plane in (width * height, width * height + cw * (height // 2)):  # U then V: grey, so the box isn't tinted
        for row in range(box_h // 2):
            start = plane + row * cw
            out[start : start + box_w // 2] = b"\x80" * (box_w // 2)
    return bytes(out)


def frame_size(width: int, height: int) -> int:
    return width * height + 2 * (width // 2) * (height // 2)


class ClipSource:
    """Decodes a clip on a loop to raw yuv420p frames, on a background thread that stays a frame or two ahead."""

    def __init__(self, path: Path, width: int, height: int):
        self.size = frame_size(width, height)
        self._frames: queue.Queue[bytes] = queue.Queue(maxsize=2)
        self._proc = subprocess.Popen(
            [
                *("ffmpeg", "-loglevel", "error", "-hwaccel", "auto", "-stream_loop", "-1", "-i", str(path)),
                *("-an", "-vf", f"scale={width}:{height}", "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1"),
            ],
            stdout=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
        )
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        out = self._proc.stdout
        while (chunk := out.read(self.size)) and len(chunk) == self.size:
            self._frames.put(chunk)

    def next(self) -> bytes | None:
        """The next frame, or None if the decoder isn't ready with one."""
        try:
            return self._frames.get_nowait()
        except queue.Empty:
            return None

    def close(self) -> None:
        self._proc.kill()
        self._proc.wait()
        while not self._frames.empty():  # unblock the reader if it's waiting to put
            self._frames.get_nowait()


_CANDIDATE = re.compile(r"^a=candidate:(\S+) (\d+) (\S+) (\d+) \S+ (\d+) typ host.*$")
WHIP_PORT = 8889  # WildBridge's default MediaMTX WHIP port


def whip_url(server: str | None, client_ip: str, drone_name: str) -> str:
    """Where WildBridge publishes: the WHIP server set in the app, else whoever connected to its telemetry."""
    host = (server or "").removeprefix("http://").removeprefix("https://").rstrip("/") or client_ip
    if ":" not in host:
        host = f"{host}:{WHIP_PORT}"
    return f"http://{host}/{drone_name.strip() or 'drone1'}/whip"


def reachable_candidates(sdp: str, host: str) -> str:
    """The WHIP answer with its ICE host candidates moved to the host we reached the server on.

    A phone tries every candidate MediaMTX offers; ffmpeg's WHIP output only tries the first, which for MediaMTX in
    Docker is the container's own address. The server's host is the one address that is known to work.
    """
    lines, seen, out = sdp.split("\r\n"), set(), []
    for line in lines:
        m = _CANDIDATE.match(line)
        if not m:
            out.append(line)
            continue
        foundation, component, transport, priority, port = m.groups()
        if (component, port) not in seen:
            seen.add((component, port))
            out.append(f"a=candidate:{foundation} {component} {transport} {priority} {host} {port} typ host")
    return "\r\n".join(out)


class WhipRelay:
    """A local stand-in for MediaMTX's WHIP endpoint that passes everything through, fixing up the ICE candidates."""

    def __init__(self, upstream: str):
        self.upstream = upstream.rstrip("/")
        self.host = httpx.URL(self.upstream).host
        relay = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):
                log.debug(fmt, *args)

            def _forward(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                keep = ("content-type", "if-match", "authorization")
                headers = {k: v for k, v in self.headers.items() if k.lower() in keep}
                try:
                    r = httpx.request(
                        self.command, relay.upstream + self.path, content=body, headers=headers, timeout=10
                    )
                except httpx.HTTPError as e:
                    log.warning("can't reach the WHIP server %s (%s)", relay.upstream, e)
                    self.send_response(502)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                content = r.content
                if self.command == "POST" and r.status_code == 201:
                    content = reachable_candidates(content.decode(), relay.host).encode()
                self.send_response(r.status_code)
                for k, v in r.headers.items():
                    if k.lower() in ("content-type", "location", "etag", "accept-patch", "link"):
                        self.send_header(k, v.replace(relay.upstream, relay.url))
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            do_POST = do_PATCH = do_DELETE = do_OPTIONS = _forward

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


class Publisher:
    """Encodes raw frames to H.264 and publishes them over WebRTC (WHIP), as WildBridge does. Restarts if MediaMTX
    goes away."""

    def __init__(self, url: str, width: int, height: int, fps: float, encoder: str = "libx264"):
        self.url, self.width, self.height, self.fps, self.encoder = url, width, height, fps, encoder
        u = httpx.URL(url)
        self._relay = WhipRelay(f"{u.scheme}://{u.host}:{u.port or WHIP_PORT}")
        self._path = u.path
        self._proc: subprocess.Popen | None = None
        self._retry_at = 0.0

    def _start(self) -> None:
        # WebRTC: constrained baseline H.264, no B-frames, a keyframe every second.
        codec = (
            ["-c:v", "h264_videotoolbox", "-realtime", "1", "-profile:v", "baseline", "-b:v", "6M"]
            if self.encoder == "h264_videotoolbox"
            else [
                "-c:v",
                "libx264",
                "-profile:v",
                "baseline",
                "-preset",
                "veryfast",
                "-tune",
                "zerolatency",
                "-b:v",
                "4M",
            ]
        )
        self._proc = subprocess.Popen(
            [
                *("ffmpeg", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "yuv420p"),
                *("-s", f"{self.width}x{self.height}", "-framerate", f"{self.fps}", "-i", "pipe:0", "-an"),
                *codec,
                *("-bf", "0", "-pix_fmt", "yuv420p", "-g", str(round(self.fps))),
                *("-f", "whip", self._relay.url + self._path),
            ],
            stdin=subprocess.PIPE,
        )
        log.info("publishing video to %s (WHIP)", self.url)

    def __call__(self, frame: bytes) -> None:
        if self._proc is None or self._proc.poll() is not None:
            if time.monotonic() < self._retry_at:
                return
            if self._proc is not None:
                log.warning("video publisher stopped (is MediaMTX running?); retrying")
            self._start()
            self._retry_at = time.monotonic() + 3
        try:
            self._proc.stdin.write(frame)
        except (BrokenPipeError, OSError):
            self._proc.kill()

    def close(self) -> None:
        if self._proc is not None:
            self._proc.kill()
        self._relay.close()


class Video:
    """Picks what the drone's camera shows, frame by frame: the station's clip on station, a card otherwise."""

    def __init__(self, drone: FootageDrone, sink, width: int = 1920, height: int = 1080, clip_source=ClipSource):
        self.drone, self.sink, self.width, self.height, self.clip_source = drone, sink, width, height, clip_source
        self.scene: tuple | None = None
        self._clip = None
        self._frame_index = 0
        self._last = card(width, height, ["STARTING"])
        self._card_at = float("-inf")

    def _wanted(self) -> tuple:
        station = self.drone.station_here()
        if station:
            return ("station", station.id)
        flight = self.drone.destination()
        if flight:
            return ("flight", flight[0])
        return ("hover",)

    def tick(self) -> bytes:
        """Sends the next frame to the sink, and returns it."""
        wanted = self._wanted()
        if wanted != self.scene:
            if self._clip is not None:
                self._clip.close()
                self._clip = None
            self.drone.showing(None)
            self.scene, self._card_at = wanted, float("-inf")
            if wanted[0] == "station":
                station = next(s for s in self.drone.site.stations if s.id == wanted[1])
                self._clip, self._frame_index = self.clip_source(station.clip, self.width, self.height), 0
                log.info("on station %s: playing %s", station.name, station.clip.name)
        if self._clip is not None:
            frame = self._clip.next()
            if frame is not None:  # otherwise the decoder is starting: hold the last frame
                self._last = frame
                self.drone.showing(self.scene[1], self._frame_index)
                self._frame_index += 1
        elif time.monotonic() - self._card_at >= CARD_REFRESH_S:
            self._card_at = time.monotonic()
            self._last = card(self.width, self.height, self._card_lines())
        self.sink(self._last)
        return self._last

    def _card_lines(self) -> list[str]:
        if self.scene[0] == "flight":
            to, metres = self.drone.destination() or (self.scene[1], 0.0)
            return ["IN FLIGHT", f"TO {to}", f"{metres:.0f} M TO GO"]
        near_home = distance_m(self.drone.lat, self.drone.lon, *self.drone.site.home) <= STATION_RADIUS_M
        return ["HOVERING", "AT HOME" if near_home else "NOT AT A STATION", "NO FOOTAGE FOR THIS SPOT"]

    def run(self, fps: float, stop: threading.Event) -> None:
        period, next_at = 1 / fps, time.monotonic()
        while not stop.is_set():
            self.tick()
            next_at += period
            delay = next_at - time.monotonic()
            if delay > 0:
                stop.wait(delay)
            else:
                next_at = time.monotonic()  # fell behind: don't try to catch up in a burst

    def close(self) -> None:
        if self._clip is not None:
            self._clip.close()


def make_sink(publisher, width: int, height: int, clock: bool = False):
    """Where the video loop sends frames: the publisher, with the local time stamped on each frame if clock."""
    if not clock:
        return publisher
    return lambda frame: publisher(stamp_clock(frame, width, height))


def put_stations(site: Site, api: str, token: str, event_id: str) -> None:
    with httpx.Client(base_url=api, headers={"Authorization": f"Bearer {token}"}, timeout=10) as client:
        for s in site.stations:
            body = {k: v for k, v in s.seed().items() if k != "id"}
            client.put(f"/v1/events/{event_id}/stations/{s.id}", json=body).raise_for_status()
            log.info("station %s (%s) saved on %s", s.id, s.name, event_id)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("site", type=Path, help="site file, e.g. footage/walmart.json")
    ap.add_argument("--name", default="drone1", help="drone name, as set in the WildBridge app: the stream path")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--http-port", type=int, default=8080)
    ap.add_argument("--telemetry-port", type=int, default=8081)
    ap.add_argument("--speedup", type=float, default=1.0, help="fly this many times faster than real time")
    ap.add_argument(
        "--whip-server",
        help="MediaMTX host[:port] for the video, as the app's WHIP server setting; default: whoever connects to the "
        "telemetry port (the adapter's machine), as WildBridge does",
    )
    ap.add_argument("--size", default="1920x1080", help="video size sent to MediaMTX")
    ap.add_argument("--fps", type=float, default=30000 / 1001)
    ap.add_argument("--encoder", choices=["libx264", "h264_videotoolbox"], default="libx264")
    ap.add_argument("--no-video", action="store_true", help="telemetry and commands only")
    ap.add_argument("--clock", action="store_true", help="stamp the local time on every frame, to measure the delay")
    ap.add_argument("--print-stations", action="store_true", help="print the stations as the Core API takes them")
    ap.add_argument(
        "--put-stations",
        metavar="EVENT_ID",
        help="save the stations on this event (needs CORE_API_URL and SUPERVISOR_TOKEN in the environment)",
    )
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    site = load_site(args.site)
    if args.print_stations:
        print(json.dumps([s.seed() for s in site.stations], indent=2))
        return
    if args.put_stations:
        put_stations(site, os.environ["CORE_API_URL"], os.environ["SUPERVISOR_TOKEN"], args.put_stations)
        return
    for s in site.stations:
        away = distance_m(*site.home, s.latitude, s.longitude)
        log.info("station %s %r: %s, %.0f m from home at %.1f m", s.id, s.name, s.clip.name, away, s.altitude_m)

    drone = FootageDrone(site, args.name)
    stop = threading.Event()
    started: list = []  # [(Video, Publisher)] once the first telemetry client connects
    lock = threading.Lock()
    if not args.no_video and shutil.which("ffmpeg") is None:
        raise SystemExit("ffmpeg isn't on PATH; install it or run with --no-video")
    width, height = (int(v) for v in args.size.split("x"))

    def start_video(client_ip: str) -> None:
        with lock:
            if args.no_video or started:
                return
            publisher = Publisher(
                whip_url(args.whip_server, client_ip, args.name), width, height, args.fps, args.encoder
            )
            video = Video(drone, make_sink(publisher, width, height, args.clock), width, height)
            started.append((video, publisher))
        threading.Thread(target=video.run, args=(args.fps, stop), daemon=True).start()

    sim = FootageSimulator(drone, args.host, args.http_port, args.telemetry_port, args.speedup, on_connect=start_video)
    sim.start()
    log.info("fake WildBridge %r: http %s:%d, telemetry %d", args.name, args.host, sim.http_port, sim.telemetry_port)
    log.info("video starts when the adapter connects to telemetry, as with the real app")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        stop.set()
        for video, publisher in started:
            video.close()
            publisher.close()
        sim.stop()


if __name__ == "__main__":
    main()
