"""What the agent needs from a drone. WildBridge (DJI) implements it today; a MAVLink adapter could tomorrow."""

from dataclasses import dataclass
from typing import Protocol


class CommandRejected(Exception):
    """The drone side refused a command, e.g. the pilot has manual override on."""


@dataclass(frozen=True)
class DroneState:
    telemetry: dict  # Core API shape: latitude, longitude, altitude_m, manual_override, home_latitude, ...
    reached_seq: int | None  # seq of the goto the drone has arrived at, if it has


class Drone(Protocol):
    def state(self) -> DroneState | None:
        """None when the link to the drone is down."""

    def goto(self, lat: float, lon: float, alt_m: float, heading_deg: float, max_speed_mps: float) -> int:
        """Start flying there; returns the seq that state().reached_seq shows on arrival."""

    def gimbal_pitch(self, pitch_deg: float) -> None: ...

    def abort(self) -> None:
        """Stop where it is and hover."""
