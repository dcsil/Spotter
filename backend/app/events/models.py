from datetime import datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlmodel import Field, SQLModel

from app.db import NullableJSONType, UTCDateTime, enum_type, utcnow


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

    A zone has a ground outline (`geo_polygon`, lat/lon, drawn on the map), a frame outline (`polygon`, fractions of
    the video frame, used when the drone reports no pose, such as replayed footage), or both. The worker tests
    people against the ground outline while it has a fresh drone pose, and against the frame outline otherwise.
    """

    __tablename__ = "eventzone"
    __table_args__ = (
        sa.CheckConstraint("pin_x >= 0 AND pin_x <= 1", name="pin_x_fraction"),
        sa.CheckConstraint("pin_y >= 0 AND pin_y <= 1", name="pin_y_fraction"),
        sa.CheckConstraint("revision >= 1", name="revision_positive"),
        sa.CheckConstraint("capacity IS NULL OR capacity >= 0", name="capacity_non_negative"),
        sa.CheckConstraint("polygon IS NOT NULL OR geo_polygon IS NOT NULL", name="has_geometry"),
    )

    id: str = Field(primary_key=True, max_length=64)
    event_id: str = Field(foreign_key="event.id", index=True, max_length=64)
    video_session_id: str = Field(foreign_key="videosession.id", index=True, max_length=64)
    name: str = Field(max_length=200)
    type: ZoneType = Field(sa_type=enum_type(ZoneType, "zone_type"))
    # [[x, y], ...] in frame fractions (0..1), at least 3 points; validated on write. Null for a zone drawn on the map.
    polygon: list[list[float]] | None = Field(default=None, sa_type=NullableJSONType)
    # [{"latitude": .., "longitude": ..}, ...] on the ground, at least 3 points, not closed; validated on write.
    geo_polygon: list[dict[str, float]] | None = Field(default=None, sa_type=NullableJSONType)
    # Position on a static site-map image, only for seeded zones.
    pin_x: float | None = None
    pin_y: float | None = None
    # People allowed in the zone. Set means the worker counts the zone for crowding instead of breaches.
    capacity: int | None = None
    # Bumped whenever geometry, type or capacity changes so incidents can be traced to the zone version that fired.
    revision: int = Field(default=1)
    # Set when a supervisor deletes the zone. Incidents keep pointing at the row, so it is never removed.
    deleted_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, nullable=False)
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=UTCDateTime, nullable=False, sa_column_kwargs={"onupdate": utcnow}
    )
