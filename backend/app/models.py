"""Every table, imported in one place so SQLModel.metadata is complete for Alembic and tests."""

from app.events.models import Event, EventZone, ZoneType
from app.fleet.models import Drone, VideoSession
from app.incidents.models import Detection, Incident, IncidentStatus

__all__ = ["Detection", "Drone", "Event", "EventZone", "Incident", "IncidentStatus", "VideoSession", "ZoneType"]
