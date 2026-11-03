"""Pure scoring functions for the eval (#12): alert log vs eval/labels.csv."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

TOLERANCE_S = 2.0


@dataclass(frozen=True)
class Label:
    clip: str
    event_id: str
    start_s: float
    end_s: float
    zone_id: str


@dataclass(frozen=True)
class Alert:
    clip: str  # clip file name, e.g. okutama-action-01.mp4
    zone_id: str  # zone id as in labels.csv (session prefix removed)
    media_time_s: float
    latency_s: float
    sent: bool = True


@dataclass
class Result:
    labels: int
    matched: list[Label] = field(default_factory=list)
    missed: list[Label] = field(default_factory=list)
    false_alerts: list[Alert] = field(default_factory=list)
    alerts: list[Alert] = field(default_factory=list)
    footage_s: float = 0.0

    @property
    def recall(self) -> float:
        return len(self.matched) / self.labels if self.labels else 0.0

    @property
    def false_per_10min(self) -> float:
        return len(self.false_alerts) / (self.footage_s / 600) if self.footage_s else 0.0

    @property
    def unsent(self) -> int:
        return sum(1 for a in self.alerts if not a.sent)


def matches(alert: Alert, label: Label, tolerance_s: float = TOLERANCE_S) -> bool:
    return (
        alert.clip == label.clip
        and alert.zone_id == label.zone_id
        and label.start_s - tolerance_s <= alert.media_time_s <= label.end_s + tolerance_s
    )


def score(labels: list[Label], alerts: list[Alert], footage_s: float, tolerance_s: float = TOLERANCE_S) -> Result:
    result = Result(labels=len(labels), alerts=list(alerts), footage_s=footage_s)
    for label in labels:
        (result.matched if any(matches(a, label, tolerance_s) for a in alerts) else result.missed).append(label)
    result.false_alerts = [a for a in alerts if not any(matches(a, lb, tolerance_s) for lb in labels)]
    return result


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(pct / 100 * len(ordered)) - 1)]


def summarize(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    return {
        "n": len(values),
        "median": statistics.median(values),
        "p95": percentile(values, 95),
        "max": max(values),
    }


def detection_latency_s(captured_at: str, inferred_at: str) -> float:
    return (datetime.fromisoformat(inferred_at) - datetime.fromisoformat(captured_at)).total_seconds()


def load_labels(path: Path) -> list[Label]:
    import csv

    with path.open() as f:
        return [
            Label(r["clip"], r["event_id"], float(r["start_s"]), float(r["end_s"]), r["zone_id"])
            for r in csv.DictReader(f)
        ]


def load_alerts(path: Path, clip: str) -> list[Alert]:
    """Read one worker ALERT_LOG (JSON lines)."""
    import json

    alerts = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        e = json.loads(line)
        if e.get("media_time_s") is None or e.get("type", "zone_breach") != "zone_breach":
            continue
        zone_id = e["zone_id"].removeprefix(f"{e['video_session_id']}-")
        alerts.append(
            Alert(
                clip,
                zone_id,
                float(e["media_time_s"]),
                detection_latency_s(e["captured_at"], e["inferred_at"]),
                bool(e.get("sent", True)),
            )
        )
    return alerts
