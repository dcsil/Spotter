from datetime import datetime

import sqlalchemy as sa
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
    __table_args__ = (
        # Alignment is all-or-nothing and needs a map to project onto.
        sa.CheckConstraint(
            "(map_frame_points IS NULL AND map_points IS NULL)"
            " OR (map_frame_points IS NOT NULL AND map_points IS NOT NULL AND map_image IS NOT NULL)",
            name="map_alignment_complete",
        ),
    )

    id: str = Field(primary_key=True, max_length=64)
    event_id: str = Field(foreign_key="event.id", index=True, max_length=64)
    drone_id: str = Field(foreign_key="drone.id", index=True, max_length=64)
    # Path on the gateway, e.g. "drone1" for rtsp://<gateway>:8554/drone1.
    stream_path: str = Field(unique=True, max_length=200)
    # Each drone covers its own area, so the site map belongs to the session. Static path, e.g. "/maps/field.svg".
    map_image: str | None = Field(default=None, max_length=512)
    # 4 landmarks in the video frame and the same 4 on the site map, [[x, y], ...] fractions (0..1).
    # The worker turns them into a projection; only accurate while the drone holds its position.
    map_frame_points: list[list[float]] | None = Field(default=None, sa_type=NullableJSONType)
    map_points: list[list[float]] | None = Field(default=None, sa_type=NullableJSONType)
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, nullable=False)
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=UTCDateTime, nullable=False, sa_column_kwargs={"onupdate": utcnow}
    )
