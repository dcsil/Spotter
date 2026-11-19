"""Drone adapter side. The adapter connects out to these routes, so it works from any network, cellular included.

1. PUT /v1/agent/drones/{id} on start: registers the drone and returns where to publish its video.
2. POST .../heartbeat every second with telemetry: returns the task the drone should be doing, or null.
3. PUT .../tasks/{task_id}/status as the task progresses.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app.auth.routes import require_drone_agent
from app.config import get_settings
from app.db import get_session, utcnow
from app.fleet.models import Drone, DroneTask, TaskStatus, VideoSession
from app.fleet.tasks import TaskOut, Telemetry, open_task, task_out

router = APIRouter(prefix="/v1/agent", tags=["drone-agent"], dependencies=[Depends(require_drone_agent)])
SessionDep = Annotated[Session, Depends(get_session)]
DroneId = Annotated[str, Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
HEARTBEAT_INTERVAL_S = 1.0

# What the adapter may report from each status. Cancelled is the supervisor's, so nothing leaves it.
TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.PENDING: {TaskStatus.ACCEPTED, TaskStatus.REJECTED, TaskStatus.FAILED},
    TaskStatus.ACCEPTED: {TaskStatus.ARRIVED, TaskStatus.FAILED},
    TaskStatus.ARRIVED: {TaskStatus.FAILED},
}


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    model: str | None = Field(default=None, max_length=200)
    adapter: str = Field(min_length=1, max_length=64, description='e.g. "wildbridge"')


class VideoTarget(BaseModel):
    video_session_id: str
    stream_path: str
    whip_url: str = Field(description="Publish the drone's video here (WebRTC WHIP)")
    rtsp_url: str = Field(description="Where the ML worker reads it back")


class Registration(BaseModel):
    drone_id: str
    video: VideoTarget | None = Field(description="Null until the drone has a video session")
    heartbeat_interval_s: float


class HeartbeatIn(BaseModel):
    telemetry: Telemetry | None = Field(description="Null when the adapter can't reach the drone")


class HeartbeatOut(BaseModel):
    task: TaskOut | None = Field(
        description="What the drone should be doing; null means hold and leave it to the pilot"
    )


class TaskStatusIn(BaseModel):
    status: TaskStatus
    detail: str | None = Field(default=None, max_length=500)


def _registered(session: Session, drone_id: str) -> Drone:
    drone = session.get(Drone, drone_id)
    if drone is None or drone.adapter is None:
        raise HTTPException(404, "Drone not registered")
    return drone


@router.put("/drones/{drone_id}", response_model=Registration)
def register(drone_id: DroneId, body: RegisterIn, session: SessionDep) -> Registration:
    drone = session.get(Drone, drone_id) or Drone(id=drone_id, name=body.name)
    drone.name, drone.model, drone.adapter, drone.last_seen_at = body.name, body.model, body.adapter, utcnow()
    session.add(drone)
    session.commit()
    vs = session.exec(
        select(VideoSession).where(VideoSession.drone_id == drone_id).order_by(col(VideoSession.created_at).desc())
    ).first()
    s = get_settings()
    video = (
        VideoTarget(
            video_session_id=vs.id,
            stream_path=vs.stream_path,
            whip_url=f"{s.media_whip_url.rstrip('/')}/{vs.stream_path}/whip",
            rtsp_url=f"{s.media_rtsp_url.rstrip('/')}/{vs.stream_path}",
        )
        if vs
        else None
    )
    return Registration(drone_id=drone_id, video=video, heartbeat_interval_s=HEARTBEAT_INTERVAL_S)


@router.post("/drones/{drone_id}/heartbeat", response_model=HeartbeatOut)
def heartbeat(drone_id: DroneId, body: HeartbeatIn, session: SessionDep) -> HeartbeatOut:
    drone = _registered(session, drone_id)
    drone.last_seen_at = utcnow()
    drone.telemetry = body.telemetry.model_dump(exclude_none=True) if body.telemetry else None
    session.add(drone)
    session.commit()
    task = open_task(session, drone_id)
    return HeartbeatOut(task=task_out(task) if task else None)


@router.put("/drones/{drone_id}/tasks/{task_id}/status", response_model=TaskOut)
def report_status(drone_id: DroneId, task_id: uuid.UUID, body: TaskStatusIn, session: SessionDep) -> TaskOut:
    _registered(session, drone_id)
    task = session.get(DroneTask, task_id, with_for_update=True)
    if task is None or task.drone_id != drone_id:
        raise HTTPException(404, "Task not found")
    if body.status != task.status:
        if body.status not in TRANSITIONS.get(task.status, set()):
            # Most often: the supervisor cancelled or replaced it while the drone was on the way.
            raise HTTPException(status.HTTP_409_CONFLICT, f"Task is {task.status}; can't become {body.status}")
        task.status, task.detail = body.status, body.detail
        session.add(task)
        session.commit()
        session.refresh(task)
    return task_out(task)
