from datetime import datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlmodel import Field, SQLModel

from app.db import JSONType, UTCDateTime, enum_type, utcnow


class ZoneType(StrEnum):
    RESTRICTED = "restricted"
    MONITOR = "monitor"
    LANDING = "landing"


class Event(SQLModel, table=True):
    __tablename__ = "event"

    id: str = Field(primary_key=True, max_length=64)
    name: str = Field(max_length=200)
    # Object-storage key of the event map image the dashboard pins zones on.
    map_image_ref: str | None = Field(default=None, max_length=512)
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, nullable=False)
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=UTCDateTime, nullable=False, sa_column_kwargs={"onupdate": utcnow}
    )


class EventZone(SQLModel, table=True):
    """A named area watched by one camera.

    Demo 1 has no camera pose, so the polygon is drawn on the video frame as fractions of width/height
    (resolution independent) and the pin is a fixed position on the event map. The spec's PostGIS ground
    polygons replace these once real telemetry exists; alerts never claim ground coordinates from video.
    """

    __tablename__ = "eventzone"
    __table_args__ = (
        sa.CheckConstraint("pin_x >= 0 AND pin_x <= 1", name="pin_x_fraction"),
        sa.CheckConstraint("pin_y >= 0 AND pin_y <= 1", name="pin_y_fraction"),
        sa.CheckConstraint("revision >= 1", name="revision_positive"),
        sa.CheckConstraint("capacity IS NULL OR capacity >= 0", name="capacity_non_negative"),
    )

    id: str = Field(primary_key=True, max_length=64)
    event_id: str = Field(foreign_key="event.id", index=True, max_length=64)
    video_session_id: str = Field(foreign_key="videosession.id", index=True, max_length=64)
    name: str = Field(max_length=200)
    type: ZoneType = Field(sa_type=enum_type(ZoneType, "zone_type"))
    # [[x, y], ...] in frame fractions (0..1), at least 3 points; validated on write.
    polygon: list[list[float]] = Field(sa_type=JSONType)
    pin_x: float
    pin_y: float
    # People allowed in the zone. Set means the worker counts the zone for crowding instead of breaches.
    capacity: int | None = None
    # Bumped whenever geometry or type changes so incidents can be traced to the zone version that fired.
    revision: int = Field(default=1)
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, nullable=False)
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=UTCDateTime, nullable=False, sa_column_kwargs={"onupdate": utcnow}
    )
