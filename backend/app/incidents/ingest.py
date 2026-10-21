import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from fastapi.exceptions import RequestValidationError
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.auth.routes import require_worker
from app.db import get_session
from app.incidents.routes import snapshot_store
from app.models import Detection, EventZone, Incident, VideoSession
from app.storage import SnapshotStore, snapshot_key

router = APIRouter(prefix="/v1/detections", tags=["worker"], dependencies=[Depends(require_worker)])
MAX_SNAPSHOT_BYTES = 5_000_000
# Detections of the same track in the same zone this close together are one incident.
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
    detection: Annotated[str, Form(description="DetectionEvent JSON")],
    snapshot: Annotated[UploadFile | None, File(description="JPEG of the frame")] = None,
) -> DetectionAccepted:
    try:
        det = DetectionEvent.model_validate_json(detection)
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

    evidence_ref = None
    if snapshot is not None:
        data = snapshot.file.read(MAX_SNAPSHOT_BYTES + 1)
        if len(data) > MAX_SNAPSHOT_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Snapshot over 5 MB")
        if not data.startswith(b"\xff\xd8"):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Snapshot must be a JPEG")
        # Unique per upload, so a losing concurrent retry can't overwrite the winner's evidence.
        key = snapshot_key(det.event_id, det.video_session_id, uuid.uuid4().hex)
        evidence_ref = store.put_snapshot(key, data)

    incident = session.exec(
        select(Incident)
        .where(
            Incident.zone_id == zone.id,
            Incident.track_id == det.track_id,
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
            first_captured_at=det.captured_at,
            last_captured_at=det.captured_at,
            evidence_ref=evidence_ref,
        )
    else:
        incident.detection_count += 1
        incident.first_captured_at = min(incident.first_captured_at, det.captured_at)
        incident.last_captured_at = max(incident.last_captured_at, det.captured_at)
        if det.confidence > incident.confidence:
            incident.confidence = det.confidence
            incident.evidence_ref = evidence_ref or incident.evidence_ref
    session.add(incident)
    session.flush()
    session.add(
        Detection(
            **det.model_dump(exclude={"bbox"}),
            incident_id=incident.id,
            evidence_ref=evidence_ref,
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
