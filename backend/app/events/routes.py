from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.auth.routes import current_supervisor
from app.db import get_session
from app.models import Drone, Event, EventZone, VideoSession, ZoneType

router = APIRouter(prefix="/v1/events", tags=["events"], dependencies=[Depends(current_supervisor)])


class ZoneOut(BaseModel):
    id: str
    name: str
    type: ZoneType
    video_session_id: str
    polygon: list[list[float]]
    pin_x: float
    pin_y: float
    capacity: int | None


class SiteMapOut(BaseModel):
    image: str = Field(description="Static path of the site map image, e.g. /maps/field.svg")


class VideoSessionOut(BaseModel):
    id: str
    drone_id: str
    drone_name: str
    stream_path: str
    map: SiteMapOut | None


class EventOut(BaseModel):
    id: str
    name: str
    map_image_ref: str | None
    video_sessions: list[VideoSessionOut]
    zones: list[ZoneOut]


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: str, session: Annotated[Session, Depends(get_session)]) -> EventOut:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(404, "Event not found")
    sessions = session.exec(
        select(VideoSession, Drone).join(Drone).where(VideoSession.event_id == event_id).order_by(VideoSession.id)
    ).all()
    zones = session.exec(select(EventZone).where(EventZone.event_id == event_id).order_by(EventZone.id)).all()
    return EventOut(
        id=event.id,
        name=event.name,
        map_image_ref=event.map_image_ref,
        video_sessions=[
            VideoSessionOut(
                id=vs.id,
                drone_id=d.id,
                drone_name=d.name,
                stream_path=vs.stream_path,
                map=None if vs.map_image is None else SiteMapOut(image=vs.map_image),
            )
            for vs, d in sessions
        ],
        zones=[ZoneOut.model_validate(z, from_attributes=True) for z in zones],
    )
