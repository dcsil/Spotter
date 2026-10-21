#!/usr/bin/env python3
"""Draw restricted-zone polygons on a video frame (pixel coordinates).

Each polygon is active for a time interval [start_s, end_s) on the clip timeline.

Usage:
  python3 eval/tools/define_polygon.py data/footage/okutama-action-01.mp4 \\
    --out worker/zones/okutama-action-01.json

Controls:
  Left click     add vertex for the current polygon
  Right click    undo last vertex
  c / Enter      close current polygon (>= 3 points) and start next
  n              set zone id (terminal prompt)
  t              set interval start_s to current frame time
  T              set interval end_s to current frame time
  j / k          step reference frame -0.5s / +0.5s
  u              undo last vertex
  d              delete last saved zone segment
  s              save JSON and quit
  q              quit without saving
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from zone_geometry import is_active_at, segment_bounds  # noqa: E402

ZONE_COLORS = [
    (0, 200, 255),
    (255, 180, 0),
    (180, 80, 255),
    (80, 255, 120),
    (255, 80, 120),
]


def load_config(path: Path) -> dict:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        sys.exit(f"{path}: expected JSON object")
    return data


def next_zone_id(existing: list[dict]) -> str:
    used = {z.get("id") for z in existing}
    n = 1
    while f"zone_restricted_{n}" in used:
        n += 1
    return f"zone_restricted_{n}"


def format_interval(zone: dict, duration: float) -> str:
    start, end = segment_bounds(zone, duration if duration > 0 else None)
    end_s = zone.get("end_s")
    end_txt = f"{end:.1f}" if end_s is not None else "end"
    return f"[{start:.1f},{end_txt})"


def draw_zones(
    img: np.ndarray,
    zones: list[dict],
    current: list[list[int]],
    current_id: str,
    t_s: float,
    duration: float,
    seg_start: float,
    seg_end: float | None,
) -> None:
    for zi, zone in enumerate(zones):
        pts = zone.get("polygon_px") or []
        if len(pts) < 2:
            continue
        active = is_active_at(zone, t_s, duration if duration > 0 else None)
        color = ZONE_COLORS[zi % len(ZONE_COLORS)]
        if not active:
            color = tuple(c // 3 for c in color)
        arr = np.array(pts, dtype=np.int32)
        thickness = 2 if active else 1
        if len(pts) >= 3:
            cv2.polylines(img, [arr], True, color, thickness)
            if active:
                overlay = img.copy()
                cv2.fillPoly(overlay, [arr], color)
                cv2.addWeighted(overlay, 0.15, img, 0.85, 0, img)
        else:
            cv2.polylines(img, [arr], False, color, thickness)
        cx, cy = arr.mean(axis=0).astype(int)
        label = f"{zone.get('id', '?')} {format_interval(zone, duration)}"
        cv2.putText(img, label, (int(cx), int(cy)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)

    for i, (x, y) in enumerate(current):
        cv2.circle(img, (x, y), 5, (0, 255, 0), -1)
        if i:
            cv2.line(img, tuple(current[i - 1]), (x, y), (0, 255, 0), 2)
    if len(current) >= 3:
        cv2.polylines(img, [np.array(current, dtype=np.int32)], True, (0, 255, 0), 2)
    end_txt = f"{seg_end:.2f}" if seg_end is not None else "clip end"
    cv2.putText(
        img,
        f"drawing {current_id} | segment [{seg_start:.2f}, {end_txt}) | {len(current)} pts",
        (10, 28),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (255, 255, 255),
        2,
    )


def read_frame(cap: cv2.VideoCapture, t_s: float, fps: float) -> np.ndarray | None:
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(t_s * fps)))
    ok, frame = cap.read()
    return frame if ok else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", type=Path)
    parser.add_argument("--at", type=float, default=0.0, help="Initial timestamp (seconds)")
    parser.add_argument(
        "--out",
        type=Path,
        help="Zone JSON path (default: worker/zones/<video-stem>.json)",
    )
    args = parser.parse_args()

    out_path = args.out or Path("worker/zones") / f"{args.video.stem}.json"
    existing = load_config(out_path)

    cap = cv2.VideoCapture(str(args.video))
    if not cap.isOpened():
        sys.exit(f"Cannot open {args.video}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps if cap.get(cv2.CAP_PROP_FRAME_COUNT) else 0.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    zones: list[dict] = list(existing.get("zones") or [])
    current: list[list[int]] = []
    t_s = max(0.0, min(args.at, duration - 0.001) if duration else args.at)
    current_zone_id = next_zone_id(zones)
    segment_start_s = t_s
    segment_end_s: float | None = None
    reference_at_s = t_s

    window = f"define_polygon — {args.video.name}"
    state = {"frame": None}

    def refresh_frame() -> bool:
        frame = read_frame(cap, t_s, fps)
        if frame is None:
            return False
        state["frame"] = frame
        return True

    if not refresh_frame():
        cap.release()
        sys.exit(f"Could not read frame at {t_s}s")

    def redraw() -> None:
        assert state["frame"] is not None
        img = state["frame"].copy()
        draw_zones(img, zones, current, current_zone_id, t_s, duration, segment_start_s, segment_end_s)
        cv2.putText(
            img,
            f"frame t={t_s:.2f}s  saved={len(zones)}  [t]/[T] interval  [s]ave [q]uit",
            (10, height - 12),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (220, 220, 220),
            1,
        )
        cv2.imshow(window, img)

    def close_current_polygon() -> None:
        nonlocal current_zone_id, segment_start_s, segment_end_s, reference_at_s
        if len(current) < 3:
            print("Need at least 3 points to close a polygon.")
            return
        end_val = segment_end_s if segment_end_s is not None else (duration if duration > 0 else None)
        entry: dict = {
            "id": current_zone_id,
            "type": "restricted",
            "start_s": round(segment_start_s, 3),
            "reference_at_s": round(reference_at_s, 3),
            "polygon_px": [list(p) for p in current],
        }
        if end_val is not None:
            entry["end_s"] = round(end_val, 3)
        zones.append(entry)
        print(
            f"Added {current_zone_id} {format_interval(entry, duration)} "
            f"({len(current)} vertices, ref @{reference_at_s:.2f}s)"
        )
        current.clear()
        current_zone_id = next_zone_id(zones)
        segment_start_s = t_s
        segment_end_s = None
        reference_at_s = t_s
        redraw()

    def on_mouse(event: int, x: int, y: int, _flags: int, _param: object) -> None:
        if event == cv2.EVENT_LBUTTONDOWN:
            current.append([x, y])
            redraw()
        elif event == cv2.EVENT_RBUTTONDOWN and current:
            current.pop()
            redraw()

    cv2.namedWindow(window)
    cv2.setMouseCallback(window, on_mouse)
    redraw()
    print(__doc__)

    while True:
        key = cv2.waitKey(50) & 0xFF
        if key in (13, 10, ord("c")):
            close_current_polygon()
        elif key == ord("u") and current:
            current.pop()
            redraw()
        elif key == ord("n"):
            cv2.destroyWindow(window)
            new_id = input(f"Zone id [{current_zone_id}]: ").strip() or current_zone_id
            current_zone_id = new_id
            cv2.namedWindow(window)
            cv2.setMouseCallback(window, on_mouse)
            redraw()
        elif key == ord("t"):
            segment_start_s = t_s
            reference_at_s = t_s
            print(f"segment start_s = {segment_start_s:.2f}")
            redraw()
        elif key == ord("T"):
            segment_end_s = t_s
            print(f"segment end_s = {segment_end_s:.2f}")
            redraw()
        elif key == ord("d") and zones:
            removed = zones.pop()
            print(f"Removed {removed.get('id')} {format_interval(removed, duration)}")
            current_zone_id = next_zone_id(zones)
            redraw()
        elif key == ord("j"):
            t_s = max(0.0, t_s - 0.5)
            if refresh_frame():
                redraw()
        elif key == ord("k"):
            t_s = min(duration - 0.001, t_s + 0.5) if duration else t_s + 0.5
            if refresh_frame():
                redraw()
        elif key == ord("s"):
            if current:
                print("Close the current polygon (c/Enter) or clear vertices (u) before saving.")
                continue
            break
        elif key == ord("q"):
            cap.release()
            cv2.destroyAllWindows()
            sys.exit(0)

    cap.release()
    cv2.destroyAllWindows()

    out = {
        "schema_version": 1,
        "clip": args.video.name,
        "width": width,
        "height": height,
        "zones": zones,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2) + "\n")
    print(f"Wrote {out_path} ({len(zones)} segment(s))")


if __name__ == "__main__":
    main()
