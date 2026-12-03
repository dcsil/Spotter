import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, Field, RootModel, ValidationError
from sqlmodel import Session, col, select

from app.auth.routes import current_supervisor
from app.db import get_session, utcnow
from app.events.geo import GeoPoint, GeoPolygon, InvalidPolygon, to_json, validate_ring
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
    polygon: list[list[float]] | None = Field(description="Frame fractions; null for a zone drawn on the map")
    geo_polygon: list[GeoPoint] | None = Field(description="Corners on the ground; null for a frame-only zone")
    pin_x: float | None
    pin_y: float | None
    capacity: int | None
    revision: int = Field(description="Goes up when the zone's outline, type or capacity changes")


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
    zones = session.exec(
        select(EventZone)
        .where(EventZone.event_id == event_id, col(EventZone.deleted_at).is_(None))
        .order_by(EventZone.id)
    ).all()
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


class ZoneIn(BaseModel):
    """What a supervisor sets on a zone drawn on the map."""

    name: str = Field(min_length=1, max_length=200)
    type: ZoneType
    capacity: int | None = Field(
        default=None, ge=0, le=100_000, description="People allowed. Set makes it a crowd zone instead of a breach zone"
    )
    geo_polygon: GeoPolygon = Field(description="Corners on the ground, at least 3, edges must not cross")


class ZoneCreate(ZoneIn):
    video_session_id: str = Field(description="The camera stream that watches this zone")


def _ring(points: list[GeoPoint]) -> list[dict[str, float]]:
    try:
        return to_json(validate_ring(points))
    except InvalidPolygon as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Invalid geo_polygon: {e}") from None


def _zone_of(session: Session, event_id: str, zone_id: str) -> EventZone:
    zone = session.get(EventZone, zone_id, with_for_update=True)
    if zone is None or zone.event_id != event_id or zone.deleted_at is not None:
        raise HTTPException(404, "Zone not found")
    return zone


@router.post(
    "/{event_id}/zones",
    response_model=ZoneOut,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"description": "Event or video session not found"}},
)
def create_zone(event_id: str, body: ZoneCreate, session: Annotated[Session, Depends(get_session)]) -> ZoneOut:
    """Draw a new zone on the ground. The worker picks it up within a few seconds."""
    if session.get(Event, event_id) is None:
        raise HTTPException(404, "Event not found")
    _session_of(session, event_id, body.video_session_id)
    zone = EventZone(
        id=f"zone_{uuid.uuid4().hex[:12]}",
        event_id=event_id,
        video_session_id=body.video_session_id,
        name=body.name,
        type=body.type,
        capacity=body.capacity,
        geo_polygon=_ring(body.geo_polygon),
    )
    session.add(zone)
    session.commit()
    session.refresh(zone)
    return ZoneOut.model_validate(zone, from_attributes=True)


@router.put("/{event_id}/zones/{zone_id}", response_model=ZoneOut, responses={404: {"description": "Zone not found"}})
def update_zone(
    event_id: str, zone_id: str, body: ZoneIn, session: Annotated[Session, Depends(get_session)]
) -> ZoneOut:
    """Change a zone. Its revision goes up when the outline, type or capacity changes, not for a rename."""
    zone = _zone_of(session, event_id, zone_id)
    ring = _ring(body.geo_polygon)
    if ring != zone.geo_polygon or body.type != zone.type or body.capacity != zone.capacity:
        zone.revision += 1
    zone.name, zone.type, zone.capacity, zone.geo_polygon = body.name, body.type, body.capacity, ring
    zone.updated_at = utcnow()
    session.add(zone)
    session.commit()
    session.refresh(zone)
    return ZoneOut.model_validate(zone, from_attributes=True)


@router.delete(
    "/{event_id}/zones/{zone_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"description": "Zone not found"}},
)
def delete_zone(event_id: str, zone_id: str, session: Annotated[Session, Depends(get_session)]) -> Response:
    """The worker stops watching it. Alerts it already raised stay, since they point at the zone."""
    zone = _zone_of(session, event_id, zone_id)
    zone.deleted_at = utcnow()
    session.add(zone)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
