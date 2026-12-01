import uuid
from datetime import datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlmodel import Field, SQLModel

from app.db import NullableJSONType, UTCDateTime, enum_type, utcnow

# Flight limits shared by stations, tasks and the API. Altitude is metres above the takeoff point (what DJI
# reports and flies to); 120 m is the Transport Canada ceiling for basic operations.
MIN_ALTITUDE_M = 2.0
MAX_ALTITUDE_M = 120.0
MIN_GIMBAL_PITCH_DEG = -90.0  # straight down
MAX_GIMBAL_PITCH_DEG = 0.0  # level; watching never needs the camera above the horizon


class Drone(SQLModel, table=True):
    __tablename__ = "drone"

    id: str = Field(primary_key=True, max_length=64)
    name: str = Field(max_length=200)
    model: str | None = Field(default=None, max_length=200)
    # Which drone adapter registered it, e.g. "wildbridge". Null for replayed footage.
    adapter: str | None = Field(default=None, max_length=64)
    # Last heartbeat from the adapter; the drone counts as online for a few seconds after it.
    last_seen_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    # Latest telemetry from that heartbeat: position, heading, gimbal, battery, manual override.
    telemetry: dict | None = Field(default=None, sa_type=NullableJSONType)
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


def _pose_checks() -> tuple[sa.CheckConstraint, ...]:
    """Where a drone is sent: a GPS point, a height above takeoff, a compass heading and a camera tilt."""
    return (
        sa.CheckConstraint("latitude >= -90 AND latitude <= 90", name="latitude_range"),
        sa.CheckConstraint("longitude >= -180 AND longitude <= 180", name="longitude_range"),
        sa.CheckConstraint(f"altitude_m >= {MIN_ALTITUDE_M} AND altitude_m <= {MAX_ALTITUDE_M}", name="altitude_range"),
        sa.CheckConstraint("heading_deg >= 0 AND heading_deg < 360", name="heading_range"),
        sa.CheckConstraint(
            f"gimbal_pitch_deg >= {MIN_GIMBAL_PITCH_DEG} AND gimbal_pitch_deg <= {MAX_GIMBAL_PITCH_DEG}",
            name="gimbal_pitch_range",
        ),
    )


class WatchStation(SQLModel, table=True):
    """A named place at the venue a drone can be sent to watch from, e.g. "North gate"."""

    __tablename__ = "watchstation"
    __table_args__ = _pose_checks()

    id: str = Field(primary_key=True, max_length=64)
    event_id: str = Field(foreign_key="event.id", index=True, max_length=64)
    name: str = Field(max_length=200)
    latitude: float
    longitude: float
    altitude_m: float
    # Compass heading the drone faces: 0 north, 90 east.
    heading_deg: float
    # Camera tilt: 0 level, -90 straight down.
    gimbal_pitch_deg: float
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, nullable=False)
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=UTCDateTime, nullable=False, sa_column_kwargs={"onupdate": utcnow}
    )


class TaskStatus(StrEnum):
    PENDING = "pending"  # created, the adapter hasn't picked it up
    ACCEPTED = "accepted"  # sent to the drone, flying there
    ARRIVED = "arrived"  # on station and watching, until replaced or cancelled
    FAILED = "failed"  # couldn't get there, or the pilot took over
    REJECTED = "rejected"  # the adapter refused it, e.g. outside its limits
    CANCELLED = "cancelled"  # by a supervisor, or replaced by a newer task


OPEN_TASK_STATUSES = (TaskStatus.PENDING, TaskStatus.ACCEPTED, TaskStatus.ARRIVED)


class DroneTask(SQLModel, table=True):
    """Fly to a pose and watch. A drone has at most one open task; a new one cancels the last.

    The pose is copied from the station when the task is made, so editing a station never moves a drone mid-flight.
    """

    __tablename__ = "dronetask"
    __table_args__ = (
        *_pose_checks(),
        sa.Index("ix_dronetask_drone_id_created_at", "drone_id", "created_at"),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    drone_id: str = Field(foreign_key="drone.id", max_length=64)
    station_id: str | None = Field(default=None, foreign_key="watchstation.id", index=True, max_length=64)
    latitude: float
    longitude: float
    altitude_m: float
    heading_deg: float
    gimbal_pitch_deg: float
    status: TaskStatus = Field(default=TaskStatus.PENDING, sa_type=enum_type(TaskStatus, "task_status"))
    # Why it failed, was rejected or cancelled.
    detail: str | None = Field(default=None, max_length=500)
    created_by: str = Field(max_length=320)
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, nullable=False)
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=UTCDateTime, nullable=False, sa_column_kwargs={"onupdate": utcnow}
    )
