import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlmodel import Field, SQLModel

from app.db import JSONType, UTCDateTime, enum_type, utcnow


class IncidentStatus(StrEnum):
    NEW = "new"
    DISPATCHED = "dispatched"
    DISMISSED = "dismissed"


def _shape_checks() -> tuple[sa.CheckConstraint, ...]:
    """Rules shared by incident and detection: what each type must carry, and map points as fractions."""
    return (
        sa.CheckConstraint("type != 'zone_breach' OR track_id IS NOT NULL", name="breach_has_track"),
        # A crowd is counted, not tracked.
        sa.CheckConstraint(
            "type != 'crowding' OR (people_count IS NOT NULL AND track_id IS NULL)", name="crowding_has_count"
        ),
        sa.CheckConstraint("people_count IS NULL OR people_count >= 0", name="people_count_non_negative"),
        sa.CheckConstraint(
            "(map_x IS NULL AND map_y IS NULL)"
            " OR (map_x >= 0 AND map_x <= 1 AND map_y IS NOT NULL AND map_y >= 0 AND map_y <= 1)",
            name="map_point_fraction",
        ),
        sa.CheckConstraint(
            "(latitude IS NULL AND longitude IS NULL)"
            " OR (latitude >= -90 AND latitude <= 90 AND longitude IS NOT NULL AND longitude >= -180"
            " AND longitude <= 180)",
            name="geo_point_range",
        ),
    )


class Incident(SQLModel, table=True):
    """What the supervisor sees and decides on.

    Breach detections of the same track in the same zone fold into one incident; crowding detections fold by zone.
    """

    __tablename__ = "incident"
    __table_args__ = (
        *_shape_checks(),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
        sa.CheckConstraint("detection_count >= 1", name="detection_count_positive"),
        sa.CheckConstraint("last_captured_at >= first_captured_at", name="captured_window"),
        # A decision is all-or-nothing: who and when are set exactly when the status leaves "new".
        sa.CheckConstraint(
            "(status = 'new' AND decided_by IS NULL AND decided_at IS NULL)"
            " OR (status != 'new' AND decided_by IS NOT NULL AND decided_at IS NOT NULL)",
            name="decision_complete",
        ),
        sa.CheckConstraint("dismiss_reason IS NULL OR status = 'dismissed'", name="dismiss_reason_only_when_dismissed"),
        # Alert feed: GET /v1/incidents?status=new ordered by time.
        sa.Index("ix_incident_status_created_at", "status", "created_at"),
        # Fold-in lookup: latest incident for this track in this zone, within the cooldown.
        sa.Index("ix_incident_zone_track_last_captured", "zone_id", "track_id", "last_captured_at"),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    zone_id: str = Field(foreign_key="eventzone.id", max_length=64)
    # Zone revision that fired, so later edits to the zone don't rewrite history.
    zone_revision: int
    type: str = Field(max_length=64)
    confidence: float
    # Breaches only; crowding has no single track.
    track_id: int | None = None
    # Latest people count (crowding) and position on the video session's site map (fractions), by capture time.
    people_count: int | None = None
    map_x: float | None = None
    map_y: float | None = None
    # Where it is on the ground, from the drone's pose; null without telemetry (replayed footage).
    latitude: float | None = None
    longitude: float | None = None
    first_captured_at: datetime = Field(sa_type=UTCDateTime, nullable=False)
    last_captured_at: datetime = Field(sa_type=UTCDateTime, nullable=False)
    created_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, nullable=False)
    # Set when the dashboard first renders the alert; created_at/first_captured_at to this is display latency (#12).
    first_seen_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    status: IncidentStatus = Field(default=IncidentStatus.NEW, sa_type=enum_type(IncidentStatus, "incident_status"))
    decided_by: str | None = Field(default=None, max_length=128)
    decided_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    dismiss_reason: str | None = Field(default=None, max_length=500)
    # Object-storage key of the snapshot shown with the alert.
    evidence_ref: str | None = Field(default=None, max_length=512)
    # Close-up of the person, from the same frame as evidence_ref. Null on older alerts.
    crop_ref: str | None = Field(default=None, max_length=512)
    detection_count: int = Field(default=1)


class Detection(SQLModel, table=True):
    """Raw detection as emitted by an ML worker. detection_id is the idempotency key (spec section 9)."""

    __tablename__ = "detection"
    __table_args__ = (
        *_shape_checks(),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
    )

    detection_id: str = Field(primary_key=True, max_length=128)
    incident_id: uuid.UUID = Field(foreign_key="incident.id", index=True)
    schema_version: str = Field(max_length=16)
    event_id: str = Field(foreign_key="event.id", max_length=64)
    drone_id: str = Field(foreign_key="drone.id", max_length=64)
    video_session_id: str = Field(foreign_key="videosession.id", max_length=64)
    zone_id: str = Field(foreign_key="eventzone.id", max_length=64)
    type: str = Field(max_length=64)
    confidence: float
    track_id: int | None = None
    people_count: int | None = None
    map_x: float | None = None
    map_y: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    model_version: str = Field(max_length=64)
    captured_at: datetime = Field(sa_type=UTCDateTime, nullable=False, index=True)
    inferred_at: datetime = Field(sa_type=UTCDateTime, nullable=False)
    received_at: datetime = Field(default_factory=utcnow, sa_type=UTCDateTime, nullable=False)
    # Position in the source file; lets the eval harness (#12) match alerts to labeled windows.
    media_time_s: float | None = None
    evidence_ref: str | None = Field(default=None, max_length=512)
    crop_ref: str | None = Field(default=None, max_length=512)
    # Full payload as received, for audit and schema evolution.
    payload: dict[str, Any] = Field(sa_type=JSONType)
