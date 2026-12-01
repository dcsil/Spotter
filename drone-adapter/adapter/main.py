"""Drone adapter: registers the drone with the Core API, routes its video, and flies the tasks it is given.

Usage (from drone-adapter/):  uv run python -m adapter.main
Settings come from the environment or ../.env: see README.md.
"""

import logging
import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

from adapter.agent import Agent, Limits
from adapter.backend import Backend
from adapter.config import Settings
from adapter.wildbridge import WildBridge

log = logging.getLogger("adapter")
ADAPTER = "wildbridge"


def _retry(what: str, call):
    while True:
        try:
            return call()
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403, 422):
                raise SystemExit(f"{what} refused ({e.response.status_code}): {e.response.text}") from None
            log.warning("%s failed (%s), retrying", what, e)
        except httpx.HTTPError as e:
            log.warning("%s unreachable (%s), retrying", what, e)
        except ValueError as e:
            # Not the reply we expect, e.g. a Wi-Fi login page answering instead.
            log.warning("%s sent something unreadable (%s), retrying", what, e)
        time.sleep(3)


def check_video(registration: dict, wildbridge_name: str) -> None:
    """WildBridge publishes to <WHIP server>/<its drone name>/whip, both set in the app. Say if they don't match."""
    video = registration["video"]
    if video is None:
        log.warning("drone %s has no video session in Spotter: video won't reach a worker", registration["drone_id"])
        return
    server = urlsplit(video["whip_url"]).netloc
    log.info("video: publish to %s, workers read %s", video["whip_url"], video["rtsp_url"])
    if wildbridge_name != video["stream_path"]:
        log.warning(
            "WildBridge's drone name is %r but Spotter expects %r: set Drone Name to %r in the app",
            wildbridge_name,
            video["stream_path"],
            video["stream_path"],
        )
    log.info("in the app, set WHIP server to %s (or leave it empty if MediaMTX runs on this machine)", server)


def step_safely(agent: Agent, register: Callable[[], object]) -> None:
    """One heartbeat. Never raises: if the loop died mid-flight, a later cancel would never reach the drone."""
    try:
        agent.step()
    except httpx.HTTPStatusError as e:
        log.warning("heartbeat failed (%s)", e)
        if e.response.status_code == 404 and "not registered" in e.response.text:
            # The Core API forgot the drone, e.g. its database was reset.
            log.warning("the Core API no longer knows this drone: registering it again")
            try:
                register()
            except (httpx.HTTPError, ValueError) as e2:
                log.warning("registering again failed (%s)", e2)
    except httpx.HTTPError as e:
        # The drone keeps doing what it was doing; WildBridge doesn't need us to finish a flight.
        log.warning("heartbeat failed (%s)", e)
    except Exception:
        log.exception("heartbeat step failed; carrying on")


def run(settings: Settings) -> None:
    wildbridge = WildBridge(settings.wildbridge_host, settings.wildbridge_http_port, settings.wildbridge_telemetry_port)
    backend = Backend(settings.core_api_url, settings.drone_agent_key.get_secret_value(), settings.drone_id)
    app_config = _retry("WildBridge", wildbridge.config)
    name = settings.drone_name or app_config.get("droneName") or settings.drone_id

    def register() -> dict:
        return backend.register(name, settings.drone_model or None, ADAPTER)

    registration = _retry("registration", register)
    log.info("registered %s (%s) with %s", settings.drone_id, name, settings.core_api_url)
    check_video(registration, app_config.get("droneName", ""))
    # Connecting to telemetry is what starts WildBridge's video.
    wildbridge.start_telemetry()

    limits = Limits(
        max_speed_mps=settings.max_speed_mps,
        max_altitude_m=settings.max_altitude_m,
        max_distance_from_home_m=settings.max_distance_from_home_m,
        arrival_timeout_s=settings.arrival_timeout_s,
    )
    agent = Agent(backend, wildbridge, limits)
    interval = registration["heartbeat_interval_s"]
    while True:
        started = time.monotonic()
        step_safely(agent, register)
        time.sleep(max(0.0, interval - (time.monotonic() - started)))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        run(Settings())
    except KeyboardInterrupt:
        log.info("stopped; the drone stays with the pilot")


if __name__ == "__main__":
    main()
