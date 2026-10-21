#!/usr/bin/env python3
"""Draft breach windows by running person detection + zone entry (bottom-centre rule).

This is a labelling aid only — review every row before committing eval/labels.csv.

  python3 eval/tools/draft_labels.py \\
    --video data/footage/okutama-action-01.mp4 \\
    --zones worker/zones/okutama-action-01.json \\
    --stride 2 --min-frames 3
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from zone_geometry import active_zones_at, load_clip_config  # noqa: E402


@dataclass
class TrackState:
    inside_streak: int = 0
    in_breach: bool = False
    breach_start_s: float | None = None
    breach_zone_id: str | None = None


def point_in_polygon(x: float, y: float, poly: list[list[int]]) -> bool:
    contour = np.array(poly, dtype=np.float32)
    return cv2.pointPolygonTest(contour, (x, y), False) >= 0


def hit_zone(zones: list[dict], feet_x: float, feet_y: float) -> dict | None:
    for z in zones:
        if point_in_polygon(feet_x, feet_y, z["polygon_px"]):
            return z
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--zones", type=Path, required=True)
    parser.add_argument("--stride", type=int, default=2, help="Process every Nth frame")
    parser.add_argument("--min-frames", type=int, default=3, help="Consecutive inside frames to open a breach")
    parser.add_argument("--model", default="yolov8n.pt")
    args = parser.parse_args()

    try:
        from ultralytics import YOLO
    except ImportError:
        sys.exit("Install ultralytics in a venv (see eval/tools/README.md)")

    config = load_clip_config(args.zones)
    clip = config["clip"]
    if not config.get("zones"):
        sys.exit(f"{args.zones}: no zones defined — run eval/tools/define_polygon.py first")

    cap = cv2.VideoCapture(str(args.video))
    if not cap.isOpened():
        sys.exit(f"Cannot open {args.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    clip_duration = frame_count / fps if frame_count else None

    model = YOLO(args.model)
    tracks: dict[int, TrackState] = {}
    events: list[dict] = []
    event_idx = 0
    frame_i = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if frame_i % args.stride != 0:
            frame_i += 1
            continue
        t_s = frame_i / fps
        zones = active_zones_at(config, t_s, clip_duration)
        results = model.track(frame, persist=True, classes=[0], verbose=False)[0]
        active_ids: set[int] = set()
        if results.boxes is not None and results.boxes.id is not None:
            for box, tid in zip(results.boxes.xyxy.cpu().numpy(), results.boxes.id.cpu().numpy().astype(int)):
                active_ids.add(tid)
                x1, y1, x2, y2 = box
                feet_x = (x1 + x2) / 2
                feet_y = y2
                st = tracks.setdefault(tid, TrackState())
                hit = hit_zone(zones, feet_x, feet_y)
                if hit is not None:
                    st.inside_streak += 1
                else:
                    if st.in_breach and st.breach_start_s is not None:
                        events.append(
                            {
                                "clip": clip,
                                "event_id": f"breach-{event_idx:03d}",
                                "start_s": round(st.breach_start_s, 2),
                                "end_s": round(t_s, 2),
                                "zone_id": st.breach_zone_id or "unknown",
                                "track_id": tid,
                            }
                        )
                        event_idx += 1
                    st.in_breach = False
                    st.breach_start_s = None
                    st.breach_zone_id = None
                    st.inside_streak = 0
                    continue
                if not st.in_breach and st.inside_streak >= args.min_frames and hit is not None:
                    st.in_breach = True
                    st.breach_zone_id = hit["id"]
                    st.breach_start_s = t_s - (args.min_frames - 1) * args.stride / fps
        for tid, st in list(tracks.items()):
            if tid not in active_ids and st.in_breach and st.breach_start_s is not None:
                events.append(
                    {
                        "clip": clip,
                        "event_id": f"breach-{event_idx:03d}",
                        "start_s": round(st.breach_start_s, 2),
                        "end_s": round(t_s, 2),
                        "zone_id": st.breach_zone_id or "unknown",
                        "track_id": tid,
                    }
                )
                event_idx += 1
                st.in_breach = False
                st.breach_start_s = None
                st.breach_zone_id = None
                st.inside_streak = 0
        frame_i += 1

    end_s = frame_i / fps
    for tid, st in tracks.items():
        if st.in_breach and st.breach_start_s is not None:
            events.append(
                {
                    "clip": clip,
                    "event_id": f"breach-{event_idx:03d}",
                    "start_s": round(st.breach_start_s, 2),
                    "end_s": round(end_s, 2),
                    "zone_id": st.breach_zone_id or "unknown",
                    "track_id": tid,
                }
            )
            event_idx += 1

    cap.release()
    for ev in events:
        print(
            f"{ev['clip']},{ev['event_id']},{ev['start_s']},{ev['end_s']},{ev['zone_id']}  "
            f"(track {ev['track_id']})"
        )


if __name__ == "__main__":
    main()
