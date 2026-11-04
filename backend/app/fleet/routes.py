from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.auth.routes import require_worker
from app.db import get_session
from app.models import EventZone, VideoSession

router = APIRouter(prefix="/v1/worker", tags=["worker"], dependencies=[Depends(require_worker)])


class WatchedZone(BaseModel):
    id: str
    name: str
    polygon: list[list[float]]
    capacity: int | None = Field(description="Set means count this zone for crowding instead of breaches")


class MapAlignment(BaseModel):
    image: str
    frame_points: list[list[float]] | None = Field(description="4 landmarks in the frame, fractions 0..1")
    map_points: list[list[float]] | None = Field(description="The same 4 landmarks on the site map, fractions 0..1")


class WorkerAssignment(BaseModel):
    video_session_id: str
    event_id: str
    drone_id: str
    zones: list[WatchedZone]
    map: MapAlignment | None = Field(description="Site map and alignment; null when the session has no map")


@router.get("/video-sessions/{video_session_id}", response_model=WorkerAssignment)
def worker_assignment(video_session_id: str, session: Annotated[Session, Depends(get_session)]) -> WorkerAssignment:
    vs = session.get(VideoSession, video_session_id)
    if vs is None:
        raise HTTPException(404, "Video session not found")
    zones = session.exec(select(EventZone).where(EventZone.video_session_id == vs.id).order_by(EventZone.id)).all()
    return WorkerAssignment(
        video_session_id=vs.id,
        event_id=vs.event_id,
        drone_id=vs.drone_id,
        zones=[WatchedZone.model_validate(z, from_attributes=True) for z in zones],
        map=None
        if vs.map_image is None
        else MapAlignment(image=vs.map_image, frame_points=vs.map_frame_points, map_points=vs.map_points),
    )
