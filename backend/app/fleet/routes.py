from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from app.auth.routes import require_worker
from app.db import get_session
from app.models import EventZone, VideoSession

router = APIRouter(prefix="/v1/worker", tags=["worker"], dependencies=[Depends(require_worker)])


class WatchedZone(BaseModel):
    id: str
    name: str
    polygon: list[list[float]]


class WorkerAssignment(BaseModel):
    video_session_id: str
    event_id: str
    drone_id: str
    zones: list[WatchedZone]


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
    )
