"""Client for the Core API's drone agent routes (/v1/agent). Every call goes out from here, so any network works."""

from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class Task:
    id: str
    status: str
    latitude: float
    longitude: float
    altitude_m: float
    heading_deg: float
    gimbal_pitch_deg: float

    @classmethod
    def from_json(cls, data: dict) -> "Task":
        return cls(**{k: data[k] for k in cls.__dataclass_fields__})


class Backend:
    def __init__(self, base_url: str, key: str, drone_id: str, timeout: float = 10):
        self.drone_id = drone_id
        self._http = httpx.Client(base_url=base_url, headers={"X-Agent-Key": key}, timeout=timeout)

    def register(self, name: str, model: str | None, adapter: str) -> dict:
        body = {"name": name, "model": model or None, "adapter": adapter}
        return self._http.put(f"/v1/agent/drones/{self.drone_id}", json=body).raise_for_status().json()

    def heartbeat(self, telemetry: dict | None) -> Task | None:
        """Report telemetry; get back the task the drone should be doing, or None (hold, the pilot has it)."""
        r = self._http.post(f"/v1/agent/drones/{self.drone_id}/heartbeat", json={"telemetry": telemetry})
        task = r.raise_for_status().json()["task"]
        return Task.from_json(task) if task else None

    def report(self, task_id: str, status: str, detail: str | None = None) -> bool:
        """False when the backend refuses it: the task was cancelled or replaced meanwhile."""
        r = self._http.put(
            f"/v1/agent/drones/{self.drone_id}/tasks/{task_id}/status", json={"status": status, "detail": detail}
        )
        if r.status_code == 409:
            return False
        r.raise_for_status()
        return True
