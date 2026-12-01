"""Supervisor side: watch stations, and sending drones to them. A pilot watches every flight and can take over."""

import uuid
from datetime import datetime
from typing import Annotated, Self

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, Field, model_validator
from sqlmodel import Session, col, select

from app.auth.routes import Supervisor, current_supervisor
from app.db import get_session
from app.fleet.models import OPEN_TASK_STATUSES, Drone, DroneTask, TaskStatus, WatchStation
from app.fleet.tasks import Pose, TaskOut, Telemetry, camera_hfov, is_online, open_task, task_out
from app.models import Event

router = APIRouter(prefix="/v1/drones", tags=["drones"], dependencies=[Depends(current_supervisor)])
stations_router = APIRouter(prefix="/v1/events", tags=["events"], dependencies=[Depends(current_supervisor)])
SessionDep = Annotated[Session, Depends(get_session)]
SupervisorDep = Annotated[Supervisor, Depends(current_supervisor)]


class StationIn(Pose):
    name: str = Field(min_length=1, max_length=200)


class StationOut(StationIn):
    id: str
    event_id: str


class DroneOut(BaseModel):
    id: str
    name: str
    model: str | None
    adapter: str | None
    online: bool
    last_seen_at: datetime | None
    telemetry: Telemetry | None
    camera_hfov_deg: float | None = Field(description="Horizontal field of view of its video; null if not configured")
    task: TaskOut | None = Field(description="The open task: pending, accepted or arrived")


class TaskIn(BaseModel):
    """Send the drone to a saved station, or to a pose given here. Exactly one of the two."""

    station_id: str | None = None
    pose: Pose | None = None

    @model_validator(mode="after")
    def one_target(self) -> Self:
        if (self.station_id is None) == (self.pose is None):
            raise ValueError("give station_id or pose, not both")
        return self


def _drone_or_404(session: Session, drone_id: str, lock: bool = False) -> Drone:
    drone = session.get(Drone, drone_id, with_for_update=lock)
    if drone is None:
        raise HTTPException(404, "Drone not found")
    return drone


def _drone_out(session: Session, drone: Drone) -> DroneOut:
    task = open_task(session, drone.id)
    return DroneOut(
        **drone.model_dump(include={"id", "name", "model", "adapter", "last_seen_at"}),
        online=is_online(drone),
        telemetry=Telemetry.model_validate(drone.telemetry) if drone.telemetry else None,
        camera_hfov_deg=camera_hfov(drone.model),
        task=task_out(task) if task else None,
    )


@router.get("", response_model=list[DroneOut])
def list_drones(session: SessionDep) -> list[DroneOut]:
    return [_drone_out(session, d) for d in session.exec(select(Drone).order_by(Drone.id)).all()]


@router.get("/{drone_id}/tasks", response_model=list[TaskOut])
def list_tasks(drone_id: str, session: SessionDep, limit: Annotated[int, Query(ge=1, le=200)] = 20) -> list[TaskOut]:
    _drone_or_404(session, drone_id)
    tasks = session.exec(
        select(DroneTask).where(DroneTask.drone_id == drone_id).order_by(col(DroneTask.created_at).desc()).limit(limit)
    ).all()
    return [task_out(t) for t in tasks]


@router.post("/{drone_id}/tasks", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(drone_id: str, body: TaskIn, session: SessionDep, supervisor: SupervisorDep) -> TaskOut:
    # Lock the drone so two supervisors can't leave it with two open tasks.
    _drone_or_404(session, drone_id, lock=True)
    if body.station_id is not None:
        station = session.get(WatchStation, body.station_id)
        if station is None:
            raise HTTPException(404, "Station not found")
        pose = Pose.model_validate(station, from_attributes=True)
    else:
        pose = body.pose
    task = DroneTask(drone_id=drone_id, station_id=body.station_id, created_by=supervisor.email, **pose.model_dump())
    for old in session.exec(
        select(DroneTask).where(DroneTask.drone_id == drone_id, col(DroneTask.status).in_(OPEN_TASK_STATUSES))
    ).all():
        old.status, old.detail = TaskStatus.CANCELLED, f"Replaced by task {task.id}"
        session.add(old)
    session.add(task)
    session.commit()
    session.refresh(task)
    return task_out(task)


@router.post("/{drone_id}/tasks/{task_id}/cancel", response_model=TaskOut)
def cancel_task(drone_id: str, task_id: uuid.UUID, session: SessionDep, supervisor: SupervisorDep) -> TaskOut:
    """The adapter stops the drone where it is and hands it back to the pilot."""
    task = session.get(DroneTask, task_id, with_for_update=True)
    if task is None or task.drone_id != drone_id:
        raise HTTPException(404, "Task not found")
    if task.status not in OPEN_TASK_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Task is already {task.status}")
    task.status, task.detail = TaskStatus.CANCELLED, f"Cancelled by {supervisor.email}"
    session.add(task)
    session.commit()
    session.refresh(task)
    return task_out(task)


@stations_router.get("/{event_id}/stations", response_model=list[StationOut])
def list_stations(event_id: str, session: SessionDep) -> list[StationOut]:
    if session.get(Event, event_id) is None:
        raise HTTPException(404, "Event not found")
    stations = session.exec(select(WatchStation).where(WatchStation.event_id == event_id).order_by(WatchStation.id))
    return [StationOut.model_validate(s, from_attributes=True) for s in stations.all()]


@stations_router.put("/{event_id}/stations/{station_id}", response_model=StationOut)
def put_station(
    event_id: str,
    station_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")],
    body: StationIn,
    session: SessionDep,
) -> StationOut:
    """Create or move a station. Tasks already made from it keep the pose they were given."""
    if session.get(Event, event_id) is None:
        raise HTTPException(404, "Event not found")
    station = session.get(WatchStation, station_id)
    if station is None:
        station = WatchStation(id=station_id, event_id=event_id, **body.model_dump())
    elif station.event_id != event_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Station id is used by another event")
    else:
        for k, v in body.model_dump().items():
            setattr(station, k, v)
    session.add(station)
    session.commit()
    session.refresh(station)
    return StationOut.model_validate(station, from_attributes=True)
