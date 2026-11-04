from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, Field, RootModel, ValidationError
from sqlmodel import Session, select

from app.auth.routes import current_supervisor
from app.db import get_session
from app.incidents.routes import snapshot_store
from app.models import Drone, Event, EventZone, VideoSession, ZoneType
from app.storage import SnapshotNotFound, SnapshotStore, site_map_key

router = APIRouter(prefix="/v1/events", tags=["events"], dependencies=[Depends(current_supervisor)])
MAX_SITE_MAP_BYTES = 10_000_000

Fraction = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Point = Annotated[list[Fraction], Field(min_length=2, max_length=2)]


class BoundaryIn(RootModel[Annotated[list[Point], Field(min_length=3)]]):
    """Monitored-area outline: at least 3 [x, y] points, fractions of the map image."""


class MapAlignmentIn(BaseModel):
    """4 landmarks seen in both the video frame and the site map image (all fractions 0..1)."""

    frame_points: Annotated[list[Point], Field(min_length=4, max_length=4)]
    map_points: Annotated[list[Point], Field(min_length=4, max_length=4)]


class SiteMapMeta(BaseModel):
    reference_at_s: float | None = Field(default=None, ge=0)
    frame_cnt: int | None = Field(default=None, ge=0)
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    telemetry: dict[str, float] | None = None


class SiteMapOut(BaseModel):
    """Uploaded site map: fetch the image from GET .../map-image with the bearer token."""

    boundary: list[list[float]]


class StaticSiteMapOut(BaseModel):
    """Fallback before a site map is uploaded: a static image bundled with the dashboard."""

    image: str = Field(description="Static path of the site map image, e.g. /maps/field.svg")


class ZoneOut(BaseModel):
    id: str
    name: str
    type: ZoneType
    video_session_id: str
    polygon: list[list[float]]
    pin_x: float
    pin_y: float
    capacity: int | None


class VideoSessionOut(BaseModel):
    id: str
    drone_id: str
    drone_name: str
    stream_path: str
    map: SiteMapOut | StaticSiteMapOut | None = None


class EventOut(BaseModel):
    id: str
    name: str
    map_image_ref: str | None
    video_sessions: list[VideoSessionOut]
    zones: list[ZoneOut]


def _site_map(vs: VideoSession) -> SiteMapOut | StaticSiteMapOut | None:
    # An uploaded map always wins; the static image only fills in until one is uploaded.
    if vs.map_image_ref is not None and vs.site_boundary is not None:
        return SiteMapOut(boundary=vs.site_boundary)
    if vs.map_image is not None:
        return StaticSiteMapOut(image=vs.map_image)
    return None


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
            VideoSessionOut(id=vs.id, drone_id=d.id, drone_name=d.name, stream_path=vs.stream_path, map=_site_map(vs))
            for vs, d in sessions
        ],
        zones=[ZoneOut.model_validate(z, from_attributes=True) for z in zones],
    )


def _session_of(session: Session, event_id: str, video_session_id: str) -> VideoSession:
    vs = session.get(VideoSession, video_session_id)
    if vs is None or vs.event_id != event_id:
        raise HTTPException(404, "Video session not found")
    return vs


def _parse(model: type[BaseModel], raw: str, field: str):
    try:
        return model.model_validate_json(raw)
    except ValidationError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Invalid {field}: {e.errors()[0]['msg']}") from None


@router.put(
    "/{event_id}/video-sessions/{video_session_id}/site-map",
    response_model=SiteMapOut,
    responses={404: {"description": "Video session not found"}, 413: {}},
)
def put_site_map(
    event_id: str,
    video_session_id: str,
    session: Annotated[Session, Depends(get_session)],
    store: Annotated[SnapshotStore, Depends(snapshot_store)],
    image: Annotated[UploadFile, File(description="JPEG of the reference frame")],
    boundary: Annotated[str, Form(description="JSON [[x, y], ...] in fractions of the image, at least 3 points")],
    meta: Annotated[str | None, Form(description="SiteMapMeta JSON")] = None,
    alignment: Annotated[str | None, Form(description="MapAlignmentIn JSON")] = None,
) -> SiteMapOut:
    """Replaces the session's site map: the reference frame photo and the monitored-area border drawn on it."""
    vs = _session_of(session, event_id, video_session_id)
    points = _parse(BoundaryIn, boundary, "boundary").root
    meta_in = _parse(SiteMapMeta, meta, "meta") if meta else None
    alignment_in = _parse(MapAlignmentIn, alignment, "alignment") if alignment else None

    data = image.file.read(MAX_SITE_MAP_BYTES + 1)
    if len(data) > MAX_SITE_MAP_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Image over 10 MB")
    if not data.startswith(b"\xff\xd8"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Image must be a JPEG")

    vs.map_image_ref = store.put_snapshot(site_map_key(event_id, video_session_id), data)
    vs.site_boundary = points
    vs.site_map_meta = meta_in.model_dump(exclude_none=True) if meta_in else None
    vs.map_alignment = alignment_in.model_dump() if alignment_in else None
    session.commit()
    return SiteMapOut(boundary=points)


@router.get(
    "/{event_id}/video-sessions/{video_session_id}/map-image",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}, 404: {"description": "No site map"}},
)
def get_map_image(
    event_id: str,
    video_session_id: str,
    session: Annotated[Session, Depends(get_session)],
    store: Annotated[SnapshotStore, Depends(snapshot_store)],
) -> Response:
    vs = _session_of(session, event_id, video_session_id)
    if vs.map_image_ref is None:
        raise HTTPException(404, "No site map for this video session")
    try:
        data, content_type = store.get_snapshot(vs.map_image_ref)
    except SnapshotNotFound:
        raise HTTPException(404, "Site map missing from storage") from None
    return Response(data, media_type=content_type, headers={"Cache-Control": "private, no-cache"})
