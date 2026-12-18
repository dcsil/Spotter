import logging
import random
import time

import httpx
from pydantic import ValidationError

from worker.breach import BreachRule
from worker.config import Settings
from worker.crowd import CrowdRule
from worker.detector import PersonTracker, model_version
from worker.pose import PoseFeed
from worker.publisher import Sender, build_crowding_event, build_event, encode_crop, encode_snapshot
from worker.sitemap import MapAlignment
from worker.source import frames
from worker.zone_feed import ZoneFeed, ZoneSet, apply_zones
from worker.zones_file import ClipZones

log = logging.getLogger("worker")

# ByteTrack numbers tracks from 1 on every start. A random per-run offset keeps a restarted worker's
# track 7 from being folded into the previous run's track 7 by the API. IDs must stay under 2**31.
TRACKS_PER_RUN = 1_000_000


def load_assignment(api: httpx.Client, video_session_id: str) -> dict:
    while True:
        try:
            return api.get(f"/v1/worker/video-sessions/{video_session_id}").raise_for_status().json()
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            if code in (401, 403, 404):
                raise SystemExit(f"API refused the assignment ({code}): check the key and session id") from None
            log.warning("API error (%s), retrying", e)
        except httpx.RequestError as e:
            log.warning("API not reachable (%s), retrying", e)
        time.sleep(3)


def run(settings: Settings) -> None:
    api = httpx.Client(
        base_url=settings.core_api_url, headers={"X-Worker-Key": settings.worker_api_key.get_secret_value()}, timeout=10
    )
    assignment = load_assignment(api, settings.video_session_id)
    zone_set = ZoneSet.from_assignment(assignment)
    zones = zone_set.zones
    if not zones:
        log.warning("no zones on %s; nothing to watch", settings.video_session_id)
    log.info("watching %d zone(s) on %s for event %s", len(zones), settings.video_session_id, assignment["event_id"])

    clip_zones = None
    if settings.zones_file:
        if "://" in settings.video_source_url:
            raise SystemExit("ZONES_FILE only works with a video file, not a live stream")
        clip_zones = ClipZones(settings.zones_file, settings.video_session_id)
        if missing := clip_zones.zone_ids - {z.id for z in zones}:
            raise SystemExit(f"zones in {settings.zones_file} unknown to the API: {sorted(missing)}")

    tracker = PersonTracker(settings.device, settings.model_path, settings.imgsz)
    crowd_rule = CrowdRule(zone_set.capacities)
    # A zone with a capacity is for crowding; one breach per person in a crowd would bury that alert.
    rule = BreachRule([z for z in zones if z.id not in crowd_rule.capacities])
    all_zones = zones
    # Zones drawn or edited on the dashboard are picked up while running. A zones file is fixed for the whole clip.
    zone_feed = ZoneFeed(api, settings.video_session_id, zone_set) if clip_zones is None else None
    if zone_feed:
        zone_feed.start()
    site_map = MapAlignment.from_assignment(assignment)
    pose_feed = PoseFeed(api, settings.video_session_id) if uses_drone_pose(settings) else None
    if pose_feed:
        pose_feed.start()
    version = model_version(settings.model_path)
    sender = Sender(api, settings.alert_log)
    track_base = random.randrange(2**31 // TRACKS_PER_RUN) * TRACKS_PER_RUN

    started, finished = time.monotonic(), False
    try:
        for processed, frame in enumerate(frames(settings.video_source_url, settings.frame_stride), start=1):
            h, w = frame.image.shape[:2]
            # Clip time for files, so eval results don't depend on CPU speed.
            now = frame.media_time_s if frame.media_time_s is not None else time.monotonic()
            if clip_zones is not None:
                all_zones = clip_zones.active_at(now)
                rule.zones = [z for z in all_zones if z.id not in crowd_rule.capacities]
            elif zone_feed is not None:
                latest = zone_feed.current()
                if changed := apply_zones(zone_set, latest, rule, crowd_rule):
                    log.info("zones changed (%s): now watching %d", ", ".join(sorted(changed)), len(latest.zones))
                zone_set, all_zones = latest, latest.zones
            tracks = tracker.track(frame.image)
            seen = pose_feed.current() if pose_feed else None
            common = {
                "event_id": assignment["event_id"],
                "drone_id": assignment["drone_id"],
                "video_session_id": settings.video_session_id,
                "captured_at": frame.captured_at,
                "media_time_s": frame.media_time_s,
                "model_version": version,
            }
            for breach in rule.update(tracks, w, h, now, seen):
                feet = breach.track.feet(w, h)
                where = site_map.project(feet) if site_map else None
                ground = seen.geo_point(feet, w, h) if seen else None
                event = build_event(
                    breach=breach, track_id=track_base + breach.track.id, map_point=where, geo_point=ground, **common
                )
                sender.submit(event, encode_snapshot(frame.image, breach, seen), encode_crop(frame.image, breach))
            for crowding in crowd_rule.update(all_zones, tracks, w, h, now, seen):
                centre = crowding.centre(w, h)
                where = site_map.project(centre) if site_map else None
                ground = seen.geo_point(centre, w, h) if seen else None
                event = build_crowding_event(crowding=crowding, map_point=where, geo_point=ground, **common)
                sender.submit(event, encode_snapshot(frame.image, crowding, seen), encode_crop(frame.image, crowding))
            if processed % 100 == 0:
                log.info("%.1f processed fps", processed / (time.monotonic() - started))
        finished = True
    except KeyboardInterrupt:
        log.info("stopping")
    finally:
        if pose_feed:
            pose_feed.stop()
        if zone_feed:
            zone_feed.stop()
        # A clean end (file mode) waits for every detection; an interrupt or crash waits briefly.
        sender.close(timeout_s=None if finished else 10)


def uses_drone_pose(settings: Settings) -> bool:
    """Only a live drone's own video matches its pose; a replayed file keeps the site map alone."""
    if settings.use_drone_pose is not None:
        return settings.use_drone_pose
    return "://" in settings.video_source_url


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, err['loc'])).upper()}: {err['msg']}" for err in e.errors())
        raise SystemExit(f"bad settings: {problems}") from None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # The pose is polled every second; the sender logs each detection itself.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        run(load_settings())
    except KeyboardInterrupt:
        log.info("stopped")
