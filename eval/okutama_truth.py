"""Demo 3 breach test: ground truth from the Okutama-Action labels, and the scoring every product shares.

The labels give a box for every person on every frame, so "someone is standing in the zone" needs no hand labelling.
"""

import math
from dataclasses import dataclass
from pathlib import Path

from worker.breach import point_in_polygon

ROOT = Path(__file__).resolve().parents[1]
FOOTAGE = ROOT / "data" / "footage"
# Our copies of the clips start a few frames into the labelled video: clip -> label frame of our first frame.
# Found by matching detections to the labels at every shift from -60 to 60 frames.
CLIPS = {"1.1.1": 22, "1.2.3": 2, "1.2.6": 0, "2.1.1": 17, "2.2.11": 22}
# Same restricted area as the demo event, as fractions of the frame.
ZONE = [(0.55, 0.35), (0.95, 0.35), (0.95, 0.95), (0.55, 0.95)]
LABEL_W, LABEL_H = 3840, 2160
FPS = 30000 / 1001
# A real entry lasts at least this long; shorter ones are a foot on the line.
MIN_ENTRY_S = 1.0
# An alert may come up to this long after the person has left.
LATE_S = 2.0


def clip_path(clip: str) -> Path:
    return FOOTAGE / f"okutama-{clip}-1080p.mp4"


def feet(box) -> tuple[float, float]:
    x1, _, x2, y2 = box
    return ((x1 + x2) / 2, y2)


@dataclass
class Entry:
    people: set[int]  # the label ids this person has over the entry
    start_s: float
    end_s: float


class Truth:
    def __init__(self, clip: str):
        # frame -> person -> box as fractions of the frame
        self.frames: dict[int, dict[int, tuple]] = {}
        for line in (FOOTAGE / f"okutama-{clip}-labels.txt").read_text().splitlines():
            p = line.split()
            if p[6] == "1":  # out of view
                continue
            box = (int(p[1]) / LABEL_W, int(p[2]) / LABEL_H, int(p[3]) / LABEL_W, int(p[4]) / LABEL_H)
            if (frame := int(p[5]) - CLIPS[clip]) >= 0:
                self.frames.setdefault(frame, {})[int(p[0])] = box
        self.entries = self._entries()

    def _entries(self) -> list[Entry]:
        runs, inside = [], {}
        for f in range(max(self.frames) + 2):
            people = self.frames.get(f, {})
            for person, start in list(inside.items()):
                if person not in people or not point_in_polygon(feet(people[person]), ZONE):
                    del inside[person]
                    runs.append((person, start, f - 1))
            for person, box in people.items():
                if person not in inside and point_in_polygon(feet(box), ZONE):
                    inside[person] = f
        # The labels restart a person's id every few hundred frames: join a run to the one that ends where it starts.
        runs.sort(key=lambda r: r[1])
        joined: list[list] = []
        for person, start, end in runs:
            box = self.frames[start][person]
            for run in joined:
                last = self.frames[run[2]][run[0]]
                if 0 <= start - run[2] <= 2 and math.dist(feet(last), feet(box)) < (box[3] - box[1]) / 2:
                    run[0], run[2] = person, end
                    run[4].add(person)
                    break
            else:
                joined.append([person, start, end, start, {person}])
        return [
            Entry(ids, first / FPS, end / FPS) for _, _, end, first, ids in joined if (end - first) / FPS >= MIN_ENTRY_S
        ]

    def at(self, t: float) -> dict[int, tuple]:
        return self.frames.get(round(t * FPS), {})


@dataclass
class Alert:
    t: float  # clip time the alert is raised
    feet: tuple[float, float]  # where the product put the person, as fractions of the frame
    seen_t: float | None = None  # clip time of the frame it was raised on, when that differs from t


def score(truth: Truth, alerts: list[Alert]) -> dict:
    """An alert belongs to an entry when it lands in the entry's time window, on that person."""

    def on(alert: Alert, entry: Entry) -> bool:
        when = alert.seen_t if alert.seen_t is not None else alert.t
        if not entry.start_s <= when <= entry.end_s + LATE_S:
            return False
        box = next((b for p, b in truth.at(min(when, entry.end_s)).items() if p in entry.people), None)
        if box is None:
            return False
        fx, fy = feet(box)
        # Within one body height of where the labelled person stands (x scaled so the distance is in frame heights).
        return math.hypot((alert.feet[0] - fx) * 16 / 9, alert.feet[1] - fy) <= box[3] - box[1]

    caught, delays = 0, []
    for entry in truth.entries:
        hits = [a.t - entry.start_s for a in alerts if on(a, entry)]
        if hits:
            caught += 1
            delays.append(min(hits))
    false = sum(not any(on(a, e) for e in truth.entries) for a in alerts)
    return {"entries": len(truth.entries), "caught": caught, "delays": delays, "alerts": len(alerts), "false": false}


def count_close(truth: Truth, t: float, counted: int) -> bool:
    """Whole-frame people count within one person of the labels."""
    return abs(counted - len(truth.at(t))) <= 1


if __name__ == "__main__":
    for c in CLIPS:
        tr = Truth(c)
        per_frame = [len(v) for v in tr.frames.values()]
        print(c, f"{len(tr.entries)} entries, {min(per_frame)}-{max(per_frame)} people on a frame")


def report(name: str, rows: dict[str, dict], counts: tuple[int, int]) -> None:
    """One line per clip, then the totals every product is compared on."""
    for clip, r in rows.items():
        print(f"{clip}: caught {r['caught']}/{r['entries']}, {r['false']} false of {r['alerts']} alerts", flush=True)
    entries = sum(r["entries"] for r in rows.values())
    caught = sum(r["caught"] for r in rows.values())
    alerts = sum(r["alerts"] for r in rows.values())
    false = sum(r["false"] for r in rows.values())
    delays = sorted(d for r in rows.values() for d in r["delays"])
    print(f"{name}: caught {caught}/{entries} = {caught / entries:.0%} of entries, {false} false of {alerts} alerts")
    if delays:
        print(f"delay from stepping in to the alert: median {delays[len(delays) // 2]:.2f} s, worst {delays[-1]:.2f} s")
    print(f"people count within one of the labels on {counts[0]}/{counts[1]} = {counts[0] / counts[1]:.0%} of frames")
