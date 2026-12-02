from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app.auth.routes import require_worker
from app.db import get_session, utcnow
from app.events.geo import GeoPoint
from app.events.routes import MapAlignmentIn
from app.fleet.tasks import Telemetry, camera_hfov, is_online
from app.models import Drone, EventZone, VideoSession

router = APIRouter(prefix="/v1/worker", tags=["worker"], dependencies=[Depends(require_worker)])


class WatchedZone(BaseModel):
    id: str
    name: str
    polygon: list[list[float]] | None = Field(description="Frame fractions; null for a zone drawn on the map")
    geo_polygon: list[GeoPoint] | None = Field(description="Corners on the ground; null for a frame-only zone")
    capacity: int | None = Field(description="Set means count this zone for crowding instead of breaches")
    revision: int = Field(description="Goes up when the zone's outline, type or capacity changes")


class WorkerAssignment(BaseModel):
    video_session_id: str
    event_id: str
    drone_id: str
    zones: list[WatchedZone]
    # Lets the worker place alerts on the site map; null until an alignment is uploaded (or seeded for the static map).
    map: MapAlignmentIn | None = None


class WorkerPose(BaseModel):
    """Where the session's drone is and where its camera points, so the worker can place alerts on the ground."""

    telemetry: Telemetry | None = Field(description="Latest telemetry; null while the drone is offline")
    age_s: float | None = Field(description="Seconds since that telemetry arrived; null with no telemetry")
    camera_hfov_deg: float | None = Field(description="Horizontal field of view of its video; null if not configured")


def _session_or_404(session: Session, video_session_id: str) -> VideoSession:
    vs = session.get(VideoSession, video_session_id)
    if vs is None:
        raise HTTPException(404, "Video session not found")
    return vs


@router.get("/video-sessions/{video_session_id}", response_model=WorkerAssignment)
def worker_assignment(video_session_id: str, session: Annotated[Session, Depends(get_session)]) -> WorkerAssignment:
    vs = _session_or_404(session, video_session_id)
    zones = session.exec(
        select(EventZone)
        .where(EventZone.video_session_id == vs.id, col(EventZone.deleted_at).is_(None))
        .order_by(EventZone.id)
    ).all()
    return WorkerAssignment(
        video_session_id=vs.id,
        event_id=vs.event_id,
        drone_id=vs.drone_id,
        zones=[WatchedZone.model_validate(z, from_attributes=True) for z in zones],
        map=MapAlignmentIn.model_validate(vs.map_alignment) if vs.map_alignment else None,
    )


@router.get("/video-sessions/{video_session_id}/pose", response_model=WorkerPose)
def worker_pose(video_session_id: str, session: Annotated[Session, Depends(get_session)]) -> WorkerPose:
    vs = _session_or_404(session, video_session_id)
    drone = session.get(Drone, vs.drone_id)
    online = drone is not None and drone.telemetry is not None and is_online(drone)
    return WorkerPose(
        telemetry=Telemetry.model_validate(drone.telemetry) if online else None,
        age_s=round((utcnow() - drone.last_seen_at).total_seconds(), 3) if online else None,
        camera_hfov_deg=camera_hfov(drone.model) if drone else None,
    )
