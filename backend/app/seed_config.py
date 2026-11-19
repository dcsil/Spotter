"""Schema for config/*.json seed files. Validates everything before the database is touched."""

from itertools import combinations
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.events.models import ZoneType
from app.fleet.tasks import Pose

Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
Fraction = Annotated[float, Field(ge=0, le=1)]
Point = tuple[Fraction, Fraction]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EventConfig(_Strict):
    id: Id
    name: str = Field(min_length=1, max_length=200)
    map_image_ref: str | None = Field(default=None, max_length=512)


class DroneConfig(_Strict):
    id: Id
    name: str = Field(min_length=1, max_length=200)
    model: str | None = Field(default=None, max_length=200)


def _area(pts: list[Point]) -> float:
    """Shoelace formula; zero for collinear or repeated points."""
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1], strict=True))) / 2


Landmarks = Annotated[list[Point], Field(min_length=4, max_length=4)]


class SiteMapConfig(_Strict):
    # Served by the dashboard as a static file (frontend/public/maps/); a strict path keeps it a same-origin image.
    image: str = Field(max_length=512, pattern=r"^/maps/[A-Za-z0-9][A-Za-z0-9._-]*\.(svg|png|jpg|jpeg|webp)$")
    frame_points: Landmarks | None = Field(default=None, description="4 landmarks in the video frame, fractions")
    map_points: Landmarks | None = Field(default=None, description="The same 4 landmarks on the map, fractions")

    @model_validator(mode="after")
    def alignment_is_solvable(self) -> Self:
        if (self.frame_points is None) != (self.map_points is None):
            raise ValueError("map: give both frame_points and map_points, or neither")
        for name, pts in (("frame_points", self.frame_points), ("map_points", self.map_points)):
            # The projection needs 4 points with no 3 on one line.
            if pts is not None and any(_area([a, b, c]) < 1e-4 for a, b, c in combinations(pts, 3)):
                raise ValueError(f"map.{name}: 3 of the 4 points are (nearly) on one line")
        return self


class VideoSessionConfig(_Strict):
    id: Id
    drone_id: Id
    stream_path: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_/-]+$")
    map: SiteMapConfig | None = None


class PinConfig(_Strict):
    x: Fraction
    y: Fraction


class ZoneConfig(_Strict):
    id: Id
    video_session_id: Id
    name: str = Field(min_length=1, max_length=200)
    type: ZoneType
    polygon: list[Point] = Field(min_length=3, description="[x, y] frame fractions, top-left is [0, 0]")
    pin: PinConfig
    capacity: int | None = Field(default=None, ge=0, le=100_000, description="Set to count the zone for crowding")

    @model_validator(mode="after")
    def polygon_has_area(self) -> Self:
        if _area(self.polygon) < 1e-6:
            raise ValueError(f"zone {self.id!r}: polygon has no area")
        return self


class StationConfig(Pose):
    """A place at the venue a drone can be sent to watch from (altitude above the takeoff point)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Id
    name: str = Field(min_length=1, max_length=200)


class SeedConfig(_Strict):
    event: EventConfig
    drones: list[DroneConfig] = Field(min_length=1)
    video_sessions: list[VideoSessionConfig] = Field(min_length=1)
    zones: list[ZoneConfig] = Field(min_length=1)
    stations: list[StationConfig] = []

    @model_validator(mode="after")
    def references_resolve(self) -> Self:
        for kind, items in (
            ("drone", self.drones),
            ("video session", self.video_sessions),
            ("zone", self.zones),
            ("station", self.stations),
        ):
            ids = [i.id for i in items]
            if dupes := {i for i in ids if ids.count(i) > 1}:
                raise ValueError(f"duplicate {kind} ids: {sorted(dupes)}")
        paths = [v.stream_path for v in self.video_sessions]
        if dupes := {p for p in paths if paths.count(p) > 1}:
            raise ValueError(f"duplicate stream paths: {sorted(dupes)}")

        drone_ids = {d.id for d in self.drones}
        session_ids = {v.id for v in self.video_sessions}
        for v in self.video_sessions:
            if v.drone_id not in drone_ids:
                raise ValueError(f"video session {v.id!r} references unknown drone {v.drone_id!r}")
        for z in self.zones:
            if z.video_session_id not in session_ids:
                raise ValueError(f"zone {z.id!r} references unknown video session {z.video_session_id!r}")
        return self
