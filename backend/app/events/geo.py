"""A zone drawn on the ground: a ring of lat/lon corners, checked before it is saved."""

import math
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

EARTH_RADIUS_M = 6_371_008.8
MIN_AREA_M2 = 1.0
MAX_VERTICES = 100
# Corners closer than this are the same corner (about a centimetre).
SAME_POINT_M = 0.01


class GeoPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
    longitude: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]


GeoPolygon = Annotated[list[GeoPoint], Field(min_length=3, max_length=MAX_VERTICES)]


class InvalidPolygon(ValueError):
    pass


def _local_metres(points: list[GeoPoint]) -> list[tuple[float, float]]:
    """East and north of the first corner. Flat-earth maths is fine at the size of a venue."""
    lat0, lon0 = points[0].latitude, points[0].longitude
    scale = math.cos(math.radians(lat0))
    return [
        (
            math.radians(p.longitude - lon0) * EARTH_RADIUS_M * scale,
            math.radians(p.latitude - lat0) * EARTH_RADIUS_M,
        )
        for p in points
    ]


def _cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _on_segment(a: tuple[float, float], b: tuple[float, float], p: tuple[float, float]) -> bool:
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def segments_cross(
    p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float], p4: tuple[float, float]
) -> bool:
    """True if segment p1-p2 touches or crosses segment p3-p4."""
    d1, d2 = _cross(p3, p4, p1), _cross(p3, p4, p2)
    d3, d4 = _cross(p1, p2, p3), _cross(p1, p2, p4)
    if ((d1 > 0 > d2) or (d1 < 0 < d2)) and ((d3 > 0 > d4) or (d3 < 0 < d4)):
        return True
    return (
        (d1 == 0 and _on_segment(p3, p4, p1))
        or (d2 == 0 and _on_segment(p3, p4, p2))
        or (d3 == 0 and _on_segment(p1, p2, p3))
        or (d4 == 0 and _on_segment(p1, p2, p4))
    )


def area_m2(points: list[GeoPoint]) -> float:
    xy = _local_metres(points)
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1], strict=True))) / 2


def validate_ring(points: list[GeoPoint]) -> list[GeoPoint]:
    """The ring without a repeated closing corner, or InvalidPolygon.

    Needs 3 distinct corners, an area of at least MIN_AREA_M2, and edges that don't cross or touch each other.
    """
    if len(points) > 1 and points[0] == points[-1]:
        points = points[:-1]
    if len(points) < 3:
        raise InvalidPolygon("a zone needs at least 3 corners")
    xy = _local_metres(points)
    for i, a in enumerate(xy):
        for b in xy[i + 1 :]:
            if math.hypot(a[0] - b[0], a[1] - b[1]) < SAME_POINT_M:
                raise InvalidPolygon("a zone can't use the same corner twice")
    n = len(xy)
    for i in range(n):
        a, b = xy[i], xy[(i + 1) % n]
        for j in range(i + 1, n):
            # Edges that share a corner always touch there; only the rest must stay apart.
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            if segments_cross(a, b, xy[j], xy[(j + 1) % n]):
                raise InvalidPolygon("a zone's edges can't cross each other")
    # After the crossing check: a bow tie has no net area, and "cross" is the more useful thing to tell the user.
    if area_m2(points) < MIN_AREA_M2:
        raise InvalidPolygon(f"a zone must cover at least {MIN_AREA_M2:g} square metre")
    return points


def to_json(points: list[GeoPoint]) -> list[dict[str, float]]:
    return [p.model_dump() for p in points]
