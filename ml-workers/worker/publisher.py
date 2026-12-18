import json
import logging
import queue
import threading
import time
import uuid
from datetime import UTC, datetime

import cv2
import httpx
import numpy as np

from worker.breach import Breach, Track, Zone
from worker.crowd import Crowding

log = logging.getLogger(__name__)
# About a minute of retries covers an API restart. Sending is in the background, so this never blocks watching.
RETRY_DELAYS_S = (1, 2, 4, 8, 15, 30)


def build_event(
    *,
    breach: Breach,
    track_id: int,
    event_id: str,
    drone_id: str,
    video_session_id: str,
    captured_at: datetime,
    media_time_s: float | None,
    model_version: str,
    map_point: list[float] | None = None,
    geo_point: dict | None = None,
) -> dict:
    event = _base(event_id, drone_id, video_session_id, breach.zone.id, captured_at, media_time_s, model_version)
    event |= {
        "track_id": track_id,
        "type": "zone_breach",
        "confidence": round(breach.track.confidence, 4),
        "bbox": [round(v, 1) for v in breach.track.box],
    }
    if map_point is not None:
        event |= {"schema_version": "1.1", "map_point": map_point}
    if geo_point is not None:
        event |= {"schema_version": "1.2", "geo_point": geo_point}
    return event


def build_crowding_event(
    *,
    crowding: Crowding,
    event_id: str,
    drone_id: str,
    video_session_id: str,
    captured_at: datetime,
    media_time_s: float | None,
    model_version: str,
    map_point: list[float] | None = None,
    geo_point: dict | None = None,
) -> dict:
    event = _base(event_id, drone_id, video_session_id, crowding.zone.id, captured_at, media_time_s, model_version)
    event |= {
        "schema_version": "1.1",
        "type": "crowding",
        "people_count": len(crowding.people),
        "confidence": round(sum(t.confidence for t in crowding.people) / len(crowding.people), 4),
        "map_point": map_point,
    }
    if geo_point is not None:
        event |= {"schema_version": "1.2", "geo_point": geo_point}
    return event


def _base(event_id, drone_id, video_session_id, zone_id, captured_at, media_time_s, model_version) -> dict:
    return {
        "schema_version": "1.0",
        "detection_id": f"det_{uuid.uuid4().hex}",
        "event_id": event_id,
        "drone_id": drone_id,
        "video_session_id": video_session_id,
        "zone_id": zone_id,
        "captured_at": captured_at.isoformat(),
        "inferred_at": datetime.now(UTC).isoformat(),
        "media_time_s": None if media_time_s is None else round(media_time_s, 3),
        "model_version": model_version,
    }


OUTLINE = (0, 0, 255)
# cv2 draws with 32-bit integers; a corner far behind the camera's edge would overflow them.
MAX_OUTLINE_PX = 100_000


def _clamp_px(v: float) -> int:
    return round(max(-MAX_OUTLINE_PX, min(MAX_OUTLINE_PX, v)))


def ground_outline_edges(zone: Zone, seen, width: int, height: int) -> list[tuple[tuple[int, int], tuple[int, int]]]:
    """The edges of the zone's ground outline as they appear in the frame at the drone's current pose.

    Edges are kept only where both ends are in front of the camera. Ends outside the frame are kept, so an edge that
    runs off the picture is drawn up to its border.
    """
    corners = []
    for lat, lon in zone.geo_polygon or []:
        c = seen.to_frame(lat, lon, width, height)
        corners.append(None if c is None else (_clamp_px(c[0] * width), _clamp_px(c[1] * height)))
    return [
        (corners[i], corners[(i + 1) % len(corners)])
        for i in range(len(corners))
        if corners[i] is not None and corners[(i + 1) % len(corners)] is not None
    ]


def annotate(image: np.ndarray, alert: Breach | Crowding, seen=None) -> np.ndarray:
    """Zone outline and the people's boxes. No face crops or identity features.

    A zone with a ground outline is drawn from where its corners are in the frame at the drone's current pose
    (`seen`), matching the ground the rules tested. Otherwise it is the zone's own frame outline.
    """
    out = image.copy()
    h, w = out.shape[:2]
    zone = alert.zone
    if zone.geo_polygon and seen is not None:
        for a, b in ground_outline_edges(zone, seen, w, h):
            cv2.line(out, a, b, OUTLINE, thickness=3)
    elif zone.polygon:
        pts = np.array([[x * w, y * h] for x, y in zone.polygon], dtype=np.int32)
        cv2.polylines(out, [pts], isClosed=True, color=OUTLINE, thickness=3)
    people = alert.people if isinstance(alert, Crowding) else [alert.track]
    for track in people:
        x1, y1, x2, y2 = (int(v) for v in track.box)
        cv2.rectangle(out, (x1, y1), (x2, y2), (0, 255, 255), 2 if len(people) > 1 else 3)
    return out


def encode_snapshot(image: np.ndarray, breach: Breach | Crowding, seen=None) -> bytes | None:
    ok, jpeg = cv2.imencode(".jpg", annotate(image, breach, seen), [cv2.IMWRITE_JPEG_QUALITY, 80])
    return jpeg.tobytes() if ok else None


# Opened from the alert. A person at 77 m is only a few dozen pixels, so the crop is scaled up.
MIN_CROP_PX = 200
# Context around the box, as a fraction of its longer side.
CROP_PAD = 0.5


def _person(alert: Breach | Crowding) -> Track | None:
    """The one person this close-up is of. A crowd has several; the clearest box wins."""
    if isinstance(alert, Crowding):
        return max(alert.people, key=lambda t: t.confidence) if alert.people else None
    return alert.track


def crop_window(box: tuple[float, float, float, float], width: int, height: int) -> tuple[int, int, int, int] | None:
    """Box plus padding, clamped to the frame. None when the box has no area."""
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    if bw < 1 or bh < 1 or width < 1 or height < 1:
        return None
    pad = CROP_PAD * max(bw, bh)
    left = max(0, int(np.floor(x1 - pad)))
    top = max(0, int(np.floor(y1 - pad)))
    right = min(width, int(np.ceil(x2 + pad)))
    bottom = min(height, int(np.ceil(y2 + pad)))
    if right - left < 1 or bottom - top < 1:
        return None
    return left, top, right, bottom


def encode_crop(image: np.ndarray, alert: Breach | Crowding) -> bytes | None:
    """Close-up of the person from the raw frame, shorter side at least 200 px. No drawn box."""
    person = _person(alert)
    if person is None:
        return None
    height, width = image.shape[:2]
    window = crop_window(person.box, width, height)
    if window is None:
        return None
    left, top, right, bottom = window
    crop = image[top:bottom, left:right]
    ch, cw = crop.shape[:2]
    short = min(ch, cw)
    if short < MIN_CROP_PX:
        scale = MIN_CROP_PX / short
        crop = cv2.resize(
            crop, (max(1, round(cw * scale)), max(1, round(ch * scale))), interpolation=cv2.INTER_CUBIC
        )
    ok, jpeg = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return jpeg.tobytes() if ok else None


def send(api: httpx.Client, event: dict, jpeg: bytes | None, crop: bytes | None = None) -> bool:
    """Same detection_id on every attempt, so the API drops duplicates."""
    files = {}
    if jpeg:
        files["snapshot"] = ("frame.jpg", jpeg, "image/jpeg")
    if crop:
        files["crop"] = ("crop.jpg", crop, "image/jpeg")
    files = files or None
    for attempt, delay in enumerate((*RETRY_DELAYS_S, 0), start=1):
        try:
            api.post("/v1/detections", data={"detection": json.dumps(event)}, files=files).raise_for_status()
            return True
        except httpx.HTTPStatusError as e:
            if e.response.status_code < 500:
                log.error("API rejected %s: %s", event["detection_id"], e.response.text)
                return False
            log.warning("API error on attempt %d: %s", attempt, e)
        except httpx.RequestError as e:
            log.warning("API unreachable on attempt %d: %s", attempt, e)
        time.sleep(delay)
    return False


class Sender:
    """Sends detections on a background thread so watching never pauses while the API is slow or down."""

    def __init__(self, api: httpx.Client, alert_log: str = "") -> None:
        self.api = api
        self.alert_file = open(alert_log, "a") if alert_log else None  # noqa: SIM115
        self.pending: queue.Queue[tuple[dict, bytes | None, bytes | None] | None] = queue.Queue()
        self.thread = threading.Thread(target=self._run, name="sender", daemon=True)
        self.thread.start()

    def submit(self, event: dict, jpeg: bytes | None, crop: bytes | None = None) -> None:
        self.pending.put((event, jpeg, crop))

    def close(self, timeout_s: float | None = None) -> None:
        """Send everything queued, then stop. Gives up after timeout_s."""
        self.pending.put(None)
        self.thread.join(timeout_s)
        if self.thread.is_alive():
            log.warning("exiting with detections unsent")
        elif self.alert_file:
            self.alert_file.close()

    def _run(self) -> None:
        while (item := self.pending.get()) is not None:
            event, jpeg, crop = item
            try:
                self._record(event, send(self.api, event, jpeg, crop))
            except Exception:
                # Never let one bad detection stop all later ones.
                log.exception("sending %s failed", event["detection_id"])

    def _record(self, event: dict, sent: bool) -> None:
        who = f"track={event['track_id']}" if "track_id" in event else f"people={event['people_count']}"
        log.info(
            "detection %s %s zone=%s %s sent=%s", event["detection_id"], event["type"], event["zone_id"], who, sent
        )
        if self.alert_file:
            self.alert_file.write(json.dumps(event | {"sent": sent}) + "\n")
            self.alert_file.flush()
