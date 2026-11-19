"""Every table, imported in one place so SQLModel.metadata is complete for Alembic and tests."""

from app.events.models import Event, EventZone, ZoneType
from app.fleet.models import Drone, DroneTask, TaskStatus, VideoSession, WatchStation
from app.incidents.models import Detection, Incident, IncidentStatus

__all__ = [
    "Detection",
    "Drone",
    "DroneTask",
    "Event",
    "EventZone",
    "Incident",
    "IncidentStatus",
    "TaskStatus",
    "VideoSession",
    "WatchStation",
    "ZoneType",
]
