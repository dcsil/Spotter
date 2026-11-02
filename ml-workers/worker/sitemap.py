from collections.abc import Sequence

import cv2
import numpy as np

from worker.breach import Point


class MapAlignment:
    """Moves a point from the video frame onto the site map using 4 landmark pairs (all fractions 0-1).

    Fixed per video session, so it is only accurate while the drone holds its position.
    """

    def __init__(self, frame_points: Sequence[Sequence[float]], map_points: Sequence[Sequence[float]]) -> None:
        if len(frame_points) != 4 or len(map_points) != 4:
            raise ValueError("map alignment needs exactly 4 frame points and 4 map points")
        self.matrix = cv2.getPerspectiveTransform(np.float32(frame_points), np.float32(map_points))

    def project(self, point: Point) -> list[float]:
        x, y = cv2.perspectiveTransform(np.float32([[point]]), self.matrix)[0][0]
        return [round(min(max(float(x), 0.0), 1.0), 4), round(min(max(float(y), 0.0), 1.0), 4)]

    @classmethod
    def from_assignment(cls, assignment: dict) -> "MapAlignment | None":
        site_map = assignment.get("map") or {}
        if not site_map.get("frame_points"):
            return None
        return cls(site_map["frame_points"], site_map["map_points"])
