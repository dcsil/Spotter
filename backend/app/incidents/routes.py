import uuid
from datetime import datetime
from functools import cache
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlmodel import Session, col, select

from app.auth.routes import current_supervisor
from app.db import get_session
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
    type: str
    confidence: float
    track_id: int
    status: IncidentStatus
    has_snapshot: bool
    first_captured_at: datetime
    created_at: datetime
    first_seen_at: datetime | None
    decided_by: str | None
    decided_at: datetime | None
    dismiss_reason: str | None


def to_out(incident: Incident, zone: EventZone) -> IncidentOut:
    return IncidentOut(
        **incident.model_dump(include=set(IncidentOut.model_fields)),
        zone_name=zone.name,
        has_snapshot=incident.evidence_ref is not None,
    )


def get_or_404(session: Session, incident_id: uuid.UUID) -> Incident:
    incident = session.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(404, "Incident not found")
    return incident


@router.get("", response_model=list[IncidentOut])
def list_incidents(
    session: SessionDep, status: IncidentStatus | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[IncidentOut]:
    query = select(Incident, EventZone).join(EventZone).order_by(col(Incident.created_at).desc()).limit(limit)
    if status is not None:
        query = query.where(Incident.status == status)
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
