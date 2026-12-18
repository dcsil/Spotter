import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from fastapi.exceptions import RequestValidationError
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, model_validator
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.auth.routes import require_worker
from app.db import get_session
from app.fleet.tasks import GeoPoint
from app.incidents.routes import snapshot_store
from app.models import Detection, EventZone, Incident, VideoSession
from app.storage import SnapshotStore, snapshot_key

router = APIRouter(prefix="/v1/detections", tags=["worker"], dependencies=[Depends(require_worker)])
MAX_SNAPSHOT_BYTES = 5_000_000


def _read_jpeg(upload: UploadFile | None, label: str) -> bytes | None:
    if upload is None:
        return None
    data = upload.file.read(MAX_SNAPSHOT_BYTES + 1)
    if len(data) > MAX_SNAPSHOT_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"{label} over 5 MB")
    if not data.startswith(b"\xff\xd8"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{label} must be a JPEG")
    return data


def _store_frame(incident: Incident, evidence_ref: str | None, crop_ref: str | None) -> None:
    """Replace the shown frame and its close-up together. A new frame with no crop clears the old one."""
    if evidence_ref is None:
        return
    incident.evidence_ref = evidence_ref
    incident.crop_ref = crop_ref


# Detections this close together are one incident: same track and zone for breaches, same zone for crowding.
FOLD_WINDOW = timedelta(seconds=60)
Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")]
Timestamp = Annotated[AwareDatetime, Field(gt=datetime(2000, 1, 1, tzinfo=UTC), lt=datetime(2100, 1, 1, tzinfo=UTC))]


class DetectionEvent(BaseModel):
    """A zone breach reported by an ML worker. Published as contracts/detection-event.v1.schema.json."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    schema_version: Literal["1.0"]
    detection_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")]
    event_id: Id
    drone_id: Id
    video_session_id: Id
    zone_id: Id
    track_id: int = Field(ge=0, le=2**31 - 1)
    type: Literal["zone_breach"]
    confidence: float = Field(ge=0, le=1)
    captured_at: Timestamp
    inferred_at: Timestamp
    media_time_s: float | None = Field(default=None, ge=0)
    model_version: str = Field(pattern=r"^[\x20-\x7e]{1,64}$")
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)


Fraction = Annotated[float, Field(ge=0, le=1)]


class DetectionEventV1_1(DetectionEvent):
    """A zone breach or crowding reported by an ML worker. Published as contracts/detection-event.v1.1.schema.json.

    Additive over 1.0: breaches keep their track, crowding carries a people count instead, and either may carry
    where it is on the video session's site map.
    """

    schema_version: Literal["1.1"]
    type: Literal["zone_breach", "crowding"]
    track_id: int | None = Field(default=None, ge=0, le=2**31 - 1, description="Required for zone_breach only")
    people_count: int | None = Field(default=None, ge=0, le=100_000, description="Required for crowding only")
    map_point: tuple[Fraction, Fraction] | None = Field(
        default=None, description="[x, y] on the site map image, fractions 0..1; absent or null when unaligned"
    )

    @model_validator(mode="after")
    def fields_match_type(self) -> Self:
        if self.type == "zone_breach" and (self.track_id is None or self.people_count is not None):
            raise ValueError("zone_breach needs track_id and no people_count")
        if self.type == "crowding" and (self.people_count is None or self.track_id is not None):
            raise ValueError("crowding needs people_count and no track_id")
        return self


class DetectionEventV1_2(DetectionEventV1_1):
    """A zone breach or crowding reported by an ML worker. Published as contracts/detection-event.v1.2.schema.json.

    Additive over 1.1: may carry where it is on the ground, worked out from the drone's pose.
    """

    schema_version: Literal["1.2"]
    geo_point: GeoPoint | None = Field(
        default=None, description="Where it is on the ground; absent or null when the drone's pose isn't known"
    )


# The worker's schema_version picks the model, so older workers keep working unchanged.
AnyDetectionEvent = TypeAdapter(
    Annotated[DetectionEvent | DetectionEventV1_1 | DetectionEventV1_2, Field(discriminator="schema_version")]
)


class DetectionAccepted(BaseModel):
    incident_id: uuid.UUID
    new_incident: bool
    duplicate: bool


def _duplicate(response: Response, existing: Detection) -> DetectionAccepted:
    response.status_code = status.HTTP_200_OK
    return DetectionAccepted(incident_id=existing.incident_id, new_incident=False, duplicate=True)


@router.post(
    "",
    response_model=DetectionAccepted,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"model": DetectionAccepted, "description": "Folded into an existing incident, or already received"},
        413: {},
    },
)
def report_detection(
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    store: Annotated[SnapshotStore, Depends(snapshot_store)],
    detection: Annotated[str, Form(description="DetectionEvent JSON, schema_version 1.0, 1.1 or 1.2")],
    snapshot: Annotated[UploadFile | None, File(description="JPEG of the frame")] = None,
    crop: Annotated[UploadFile | None, File(description="JPEG close-up of the person, from the same frame")] = None,
) -> DetectionAccepted:
    try:
        det = AnyDetectionEvent.validate_json(detection)
    except ValidationError as e:
        raise RequestValidationError(e.errors(include_url=False, include_input=False, include_context=False)) from None

    # Workers retry, so the same detection can arrive twice.
    if existing := session.get(Detection, det.detection_id):
        return _duplicate(response, existing)

    # Locking the zone serialises ingest per zone, so concurrent detections can't both open an incident.
    zone = session.get(EventZone, det.zone_id, with_for_update=True)
    vs = session.get(VideoSession, det.video_session_id)
    if (
        zone is None
        or vs is None
        or zone.video_session_id != vs.id
        or zone.event_id != det.event_id
        or vs.event_id != det.event_id
        or vs.drone_id != det.drone_id
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown event, drone, video session or zone")

    frame = _read_jpeg(snapshot, "Snapshot")
    close_up = _read_jpeg(crop, "Crop")
    # One token for both objects, so a losing concurrent retry can't overwrite the winner.
    token = uuid.uuid4().hex
    evidence_ref = None
    if frame is not None:
        evidence_ref = store.put_snapshot(snapshot_key(det.event_id, det.video_session_id, token), frame)
    crop_ref = None
    if close_up is not None:
        crop_key = snapshot_key(det.event_id, det.video_session_id, f"{token}-crop")
        crop_ref = store.put_snapshot(crop_key, close_up)

    people_count = getattr(det, "people_count", None)
    map_x, map_y = getattr(det, "map_point", None) or (None, None)
    geo = getattr(det, "geo_point", None)
    latitude, longitude = (geo.latitude, geo.longitude) if geo else (None, None)
    crowding = det.type == "crowding"
    # A crowd has no track, so it folds by zone alone.
    same = [Incident.zone_id == zone.id, Incident.type == det.type]
    if not crowding:
        same.append(Incident.track_id == det.track_id)
    incident = session.exec(
        select(Incident)
        .where(
            *same,
            Incident.last_captured_at >= det.captured_at - FOLD_WINDOW,
            Incident.first_captured_at <= det.captured_at + FOLD_WINDOW,
        )
        .order_by(col(Incident.last_captured_at).desc())
    ).first()
    new_incident = incident is None
    if incident is None:
        incident = Incident(
            zone_id=zone.id,
            zone_revision=zone.revision,
            type=det.type,
            confidence=det.confidence,
            track_id=det.track_id,
            people_count=people_count,
            map_x=map_x,
            map_y=map_y,
            latitude=latitude,
            longitude=longitude,
            first_captured_at=det.captured_at,
            last_captured_at=det.captured_at,
            evidence_ref=evidence_ref,
            crop_ref=crop_ref,
        )
    else:
        # Count and position show the most recently captured detection, not the last one to arrive.
        latest = det.captured_at >= incident.last_captured_at
        incident.detection_count += 1
        incident.first_captured_at = min(incident.first_captured_at, det.captured_at)
        incident.last_captured_at = max(incident.last_captured_at, det.captured_at)
        if det.confidence > incident.confidence:
            incident.confidence = det.confidence
            if not crowding:
                _store_frame(incident, evidence_ref, crop_ref)
        if latest:
            if people_count is not None:
                incident.people_count = people_count
            if map_x is not None:
                incident.map_x, incident.map_y = map_x, map_y
            if latitude is not None:
                incident.latitude, incident.longitude = latitude, longitude
            # A crowd snapshot should match the count shown next to it.
            if crowding:
                _store_frame(incident, evidence_ref, crop_ref)
    session.add(incident)
    session.flush()
    session.add(
        Detection(
            **det.model_dump(exclude={"bbox", "map_point", "geo_point"}),
            map_x=map_x,
            map_y=map_y,
            latitude=latitude,
            longitude=longitude,
            incident_id=incident.id,
            evidence_ref=evidence_ref,
            crop_ref=crop_ref,
            payload=det.model_dump(mode="json"),
        )
    )
    try:
        session.commit()
    except IntegrityError:
        # A retry that arrived at the same moment won the insert.
        session.rollback()
        if existing := session.get(Detection, det.detection_id):
            return _duplicate(response, existing)
        raise
    if new_incident:
        return DetectionAccepted(incident_id=incident.id, new_incident=True, duplicate=False)
    response.status_code = status.HTTP_200_OK
    return DetectionAccepted(incident_id=incident.id, new_incident=False, duplicate=False)
