"""Poses, tasks and the rules both the supervisor and the drone adapter routes share."""

import uuid
from datetime import datetime, timedelta
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session, col, select

from app.config import get_settings
from app.db import utcnow
from app.fleet.models import (
    MAX_ALTITUDE_M,
    MAX_GIMBAL_PITCH_DEG,
    MIN_ALTITUDE_M,
    MIN_GIMBAL_PITCH_DEG,
    OPEN_TASK_STATUSES,
    Drone,
    DroneTask,
    TaskStatus,
)

# A drone is online this long after its last heartbeat. Adapters beat every second.
ONLINE_WINDOW = timedelta(seconds=10)

Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]


class GeoPoint(BaseModel):
    latitude: Latitude
    longitude: Longitude


class Pose(BaseModel):
    """Where to watch from. Altitude is metres above the takeoff point, as DJI flies it."""

    latitude: Latitude
    longitude: Longitude
    altitude_m: float = Field(ge=MIN_ALTITUDE_M, le=MAX_ALTITUDE_M, allow_inf_nan=False)
    heading_deg: float = Field(ge=0, lt=360, allow_inf_nan=False, description="0 north, 90 east")
    gimbal_pitch_deg: float = Field(
        ge=MIN_GIMBAL_PITCH_DEG, le=MAX_GIMBAL_PITCH_DEG, allow_inf_nan=False, description="0 level, -90 down"
    )


class Telemetry(BaseModel):
    """What the adapter reads from the drone. Every field is optional: adapters report what their drone has."""

    model_config = ConfigDict(extra="ignore")

    latitude: Latitude | None = None
    longitude: Longitude | None = None
    altitude_m: float | None = Field(default=None, allow_inf_nan=False)
    heading_deg: float | None = Field(default=None, allow_inf_nan=False)
    gimbal_pitch_deg: float | None = Field(default=None, allow_inf_nan=False)
    gimbal_yaw_deg: float | None = Field(default=None, allow_inf_nan=False)
    battery_percent: int | None = Field(default=None, ge=0, le=100)
    satellites: int | None = Field(default=None, ge=0)
    # True while the pilot has taken over on the controller; the adapter sends no commands then.
    manual_override: bool | None = None
    flight_mode: str | None = Field(default=None, max_length=64)
    home_latitude: Latitude | None = None
    home_longitude: Longitude | None = None


class TaskOut(Pose):
    id: uuid.UUID
    drone_id: str
    station_id: str | None
    status: TaskStatus
    detail: str | None
    created_by: str
    created_at: datetime
    updated_at: datetime


def task_out(task: DroneTask) -> TaskOut:
    return TaskOut.model_validate(task, from_attributes=True)


def open_task(session: Session, drone_id: str) -> DroneTask | None:
    return session.exec(
        select(DroneTask)
        .where(DroneTask.drone_id == drone_id, col(DroneTask.status).in_(OPEN_TASK_STATUSES))
        .order_by(col(DroneTask.created_at).desc())
    ).first()


def is_online(drone: Drone) -> bool:
    return drone.last_seen_at is not None and utcnow() - drone.last_seen_at <= ONLINE_WINDOW


def camera_hfov(model: str | None) -> float | None:
    """Horizontal field of view of this drone model's video, or None if it isn't configured."""
    return get_settings().camera_hfov_deg.get(model) if model else None
