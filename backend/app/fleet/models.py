from datetime import datetime

from sqlmodel import Field, SQLModel

from app.db import NullableJSONType, UTCDateTime, utcnow


class Drone(SQLModel, table=True):
    __tablename__ = "drone"

    id: str = Field(primary_key=True, max_length=64)
    name: str = Field(max_length=200)
    model: str | None = Field(default=None, max_length=200)
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, nullable=False)
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=UTCDateTime, nullable=False, sa_column_kwargs={"onupdate": utcnow}
    )


class VideoSession(SQLModel, table=True):
    """One camera stream on the Media Gateway, tied to the drone and event it covers (spec section 7.1)."""

    __tablename__ = "videosession"

    id: str = Field(primary_key=True, max_length=64)
    event_id: str = Field(foreign_key="event.id", index=True, max_length=64)
    drone_id: str = Field(foreign_key="drone.id", index=True, max_length=64)
    # Path on the gateway, e.g. "drone1" for rtsp://<gateway>:8554/drone1.
    stream_path: str = Field(unique=True, max_length=200)
    # Object-storage key of the reference frame the dashboard shows as this session's site map.
    map_image_ref: str | None = Field(default=None, max_length=512)
    # [[x, y], ...] outline of the monitored area, in fractions (0..1) of the map image.
    site_boundary: list[list[float]] | None = Field(default=None, sa_type=NullableJSONType)
    # Where the reference frame came from: {reference_at_s, frame_cnt, width, height, telemetry}.
    site_map_meta: dict | None = Field(default=None, sa_type=NullableJSONType)
    # {frame_points, map_points}: 4 landmark pairs (fractions) the worker uses to place alerts on the map.
    # Comes with the uploaded site map; the seed only fills it for a session with no upload.
    map_alignment: dict | None = Field(default=None, sa_type=NullableJSONType)
    # Fallback before a site map is uploaded: static image bundled with the dashboard, e.g. "/maps/field.svg".
    map_image: str | None = Field(default=None, max_length=512)
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, nullable=False)
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=UTCDateTime, nullable=False, sa_column_kwargs={"onupdate": utcnow}
    )
