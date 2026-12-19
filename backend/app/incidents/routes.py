import uuid
from datetime import datetime
from functools import cache
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app.auth.routes import Supervisor, current_supervisor
from app.db import get_session, utcnow
from app.fleet.tasks import GeoPoint
from app.models import EventZone, Incident, IncidentStatus
from app.storage import SnapshotNotFound, SnapshotStore

router = APIRouter(prefix="/v1/incidents", tags=["incidents"], dependencies=[Depends(current_supervisor)])
SessionDep = Annotated[Session, Depends(get_session)]


@cache
def snapshot_store() -> SnapshotStore:
    return SnapshotStore.from_settings()


class IncidentOut(BaseModel):
    id: uuid.UUID
    zone_id: str
    zone_name: str
    # Which session's site map map_point is on (GET /v1/events/{id} video_sessions[].map.image).
    video_session_id: str
    type: str
    confidence: float
    track_id: int | None = Field(description="zone_breach only")
    people_count: int | None = Field(description="Latest count, crowding only")
    map_point: tuple[float, float] | None = Field(description="Latest [x, y] on the site map, fractions 0..1")
    geo_point: GeoPoint | None = Field(description="Latest position on the ground, from the drone's pose")
    status: IncidentStatus
    has_snapshot: bool
    has_crop: bool
    detection_count: int
    first_captured_at: datetime
    last_captured_at: datetime
    created_at: datetime
    first_seen_at: datetime | None
    decided_by: str | None
    decided_at: datetime | None
    dismiss_reason: str | None


def to_out(incident: Incident, zone: EventZone) -> IncidentOut:
    return IncidentOut(
        **incident.model_dump(include=set(IncidentOut.model_fields)),
        zone_name=zone.name,
        video_session_id=zone.video_session_id,
        map_point=None if incident.map_x is None else (incident.map_x, incident.map_y),
        geo_point=None if incident.latitude is None else GeoPoint.model_validate(incident, from_attributes=True),
        has_snapshot=incident.evidence_ref is not None,
        has_crop=incident.crop_ref is not None,
    )


def get_or_404(session: Session, incident_id: uuid.UUID, lock: bool = False) -> Incident:
    incident = session.get(Incident, incident_id, with_for_update=lock)
    if incident is None:
        raise HTTPException(404, "Incident not found")
    return incident


@router.get("", response_model=list[IncidentOut])
def list_incidents(
    session: SessionDep,
    status: IncidentStatus | None = None,
    event_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[IncidentOut]:
    query = select(Incident, EventZone).join(EventZone).order_by(col(Incident.created_at).desc()).limit(limit)
    if status is not None:
        query = query.where(Incident.status == status)
    if event_id is not None:
        query = query.where(EventZone.event_id == event_id)
    return [to_out(i, z) for i, z in session.exec(query).all()]


@router.get("/{incident_id}", response_model=IncidentOut)
def get_incident(incident_id: uuid.UUID, session: SessionDep) -> IncidentOut:
    incident = get_or_404(session, incident_id)
    return to_out(incident, session.get(EventZone, incident.zone_id))


@router.get("/{incident_id}/snapshot", response_class=Response, responses={200: {"content": {"image/jpeg": {}}}})
def get_snapshot(
    incident_id: uuid.UUID, session: SessionDep, store: Annotated[SnapshotStore, Depends(snapshot_store)]
) -> Response:
    incident = get_or_404(session, incident_id)
    if incident.evidence_ref is None:
        raise HTTPException(404, "No snapshot for this incident")
    try:
        data, content_type = store.get_snapshot(incident.evidence_ref)
    except SnapshotNotFound:
        raise HTTPException(404, "Snapshot missing from storage") from None
    return Response(data, media_type=content_type, headers={"Cache-Control": "private, max-age=3600"})


@router.get("/{incident_id}/crop", response_class=Response, responses={200: {"content": {"image/jpeg": {}}}})
def get_crop(
    incident_id: uuid.UUID, session: SessionDep, store: Annotated[SnapshotStore, Depends(snapshot_store)]
) -> Response:
    incident = get_or_404(session, incident_id)
    if incident.crop_ref is None:
        raise HTTPException(404, "No close-up for this incident")
    try:
        data, content_type = store.get_snapshot(incident.crop_ref)
    except SnapshotNotFound:
        raise HTTPException(404, "Close-up missing from storage") from None
    return Response(data, media_type=content_type, headers={"Cache-Control": "private, max-age=3600"})


@router.post("/{incident_id}/seen", response_model=IncidentOut, responses={404: {"description": "Incident not found"}})
def mark_seen(incident_id: uuid.UUID, session: SessionDep) -> IncidentOut:
    """Called when the alert first renders on the dashboard, for measuring alert latency."""
    incident = get_or_404(session, incident_id, lock=True)
    if incident.first_seen_at is None:
        incident.first_seen_at = utcnow()
        session.commit()
        session.refresh(incident)
    return to_out(incident, session.get(EventZone, incident.zone_id))


class DismissRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


def _decide(
    session: Session,
    incident_id: uuid.UUID,
    supervisor: Supervisor,
    decision: IncidentStatus,
    reason: str | None = None,
) -> IncidentOut:
    # Locked so two supervisors deciding at once can't both win.
    incident = get_or_404(session, incident_id, lock=True)
    if incident.status != IncidentStatus.NEW:
        raise HTTPException(409, f"Incident already {incident.status.value}")
    incident.status = decision
    incident.decided_by = supervisor.id
    incident.decided_at = utcnow()
    incident.dismiss_reason = reason
    session.commit()
    session.refresh(incident)
    return to_out(incident, session.get(EventZone, incident.zone_id))


DECISION_ERRORS = {404: {"description": "Incident not found"}, 409: {"description": "Already decided"}}


@router.post("/{incident_id}/dispatch", response_model=IncidentOut, responses=DECISION_ERRORS)
def dispatch(
    incident_id: uuid.UUID, session: SessionDep, supervisor: Annotated[Supervisor, Depends(current_supervisor)]
) -> IncidentOut:
    return _decide(session, incident_id, supervisor, IncidentStatus.DISPATCHED)


@router.post("/{incident_id}/dismiss", response_model=IncidentOut, responses=DECISION_ERRORS)
def dismiss(
    incident_id: uuid.UUID,
    session: SessionDep,
    supervisor: Annotated[Supervisor, Depends(current_supervisor)],
    body: DismissRequest | None = None,
) -> IncidentOut:
    reason = ((body.reason if body else None) or "").strip() or None
    return _decide(session, incident_id, supervisor, IncidentStatus.DISMISSED, reason)
