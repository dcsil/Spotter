from datetime import datetime

from sqlmodel import Field, SQLModel

from app.db import UTCDateTime, utcnow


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
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, nullable=False)
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=UTCDateTime, nullable=False, sa_column_kwargs={"onupdate": utcnow}
    )
