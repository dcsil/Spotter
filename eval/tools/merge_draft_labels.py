#!/usr/bin/env python3
"""Merge draft_labels.py stdout: combine fragments per clip/zone_id/track within a gap (seconds)."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass


@dataclass
class Ev:
    clip: str
    start_s: float
    end_s: float
    zone_id: str
    track_id: int


LINE = re.compile(
    r"^(?P<clip>[^,]+),breach-\d+,(?P<start>[\d.]+),(?P<end>[\d.]+),(?P<zone>[^ ]+)\s+\(track (?P<track>\d+)\)"
)


def parse(lines: list[str]) -> list[Ev]:
    out: list[Ev] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        m = LINE.match(line)
        if not m:
            continue
        out.append(
            Ev(
                clip=m.group("clip"),
                start_s=float(m.group("start")),
                end_s=float(m.group("end")),
                zone_id=m.group("zone"),
                track_id=int(m.group("track")),
            )
        )
    return out


def merge(events: list[Ev], gap_s: float = 1.0) -> list[Ev]:
    if not events:
        return []
    events = sorted(events, key=lambda e: (e.clip, e.zone_id, e.track_id, e.start_s))
    merged: list[Ev] = []
    cur = events[0]
    for ev in events[1:]:
        if ev.clip == cur.clip and ev.zone_id == cur.zone_id and ev.track_id == cur.track_id:
            if ev.start_s <= cur.end_s + gap_s:
                cur = Ev(cur.clip, cur.start_s, max(cur.end_s, ev.end_s), cur.zone_id, cur.track_id)
                continue
        merged.append(cur)
        cur = ev
    merged.append(cur)
    return merged


def main() -> None:
    gap = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
    events = merge(parse(sys.stdin.readlines()), gap_s=gap)
    for i, ev in enumerate(events):
        print(f"{ev.clip},breach-{i:03d},{ev.start_s:.2f},{ev.end_s:.2f},{ev.zone_id}  (track {ev.track_id})")


if __name__ == "__main__":
    main()
