#!/usr/bin/env python3
"""Draw the monitored-area border on a hover frame and save it as a site map (photo + outline).

The frame becomes the dashboard map for a video session. Pick a frame where the whole area is in view.

Usage:
  python3 eval/tools/define_site_map.py data/footage/hover.mp4 --at 12 \\
    --srt data/footage/hover.SRT --out data/site-maps/hover
  # then, to publish it (see upload_site_map.py):
  cd ml-workers && uv run python ../eval/tools/upload_site_map.py ../data/site-maps/hover \\
    --api http://localhost:8000 --event evt_demo1 --session drone1

--srt (optional) stores the GPS and altitude for that frame next to the map. --frame N picks the frame by
its FrameCnt in the SRT instead of --at. --identity-alignment says the live stream starts from this same view,
so alerts land at the same spot on the map (use it when the drone holds the hover position).

Scripted: repeat --boundary X,Y (fractions of the frame) to skip the window.

Controls:
  Left click     add a vertex
  Right click    undo last vertex
  c / Enter      close the border (>= 3 points)
  j / k          step the frame -0.5s / +0.5s (clears the border)
  s              save and quit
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
from parse_dji_srt import load_srt, row_for_frame  # noqa: E402
from zone_geometry import polygon_px_to_fractions  # noqa: E402

CORNERS = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]


def read_frame(cap: cv2.VideoCapture, index: int) -> np.ndarray | None:
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, index))
    ok, frame = cap.read()
    return frame if ok else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", type=Path)
    parser.add_argument("--at", type=float, default=0.0, help="Initial timestamp (seconds)")
    parser.add_argument("--frame", type=int, help="Initial frame as the SRT FrameCnt (1-based); overrides --at")
    parser.add_argument("--srt", type=Path, help="DJI telemetry SRT for this video")
    parser.add_argument("--identity-alignment", action="store_true", help="Map alerts 1:1 from this frame")
    parser.add_argument(
        "--boundary",
        action="append",
        metavar="X,Y",
        help="Skip the window and use these border points (fractions 0..1 of the frame). Repeat for each vertex.",
    )
    parser.add_argument("--out", type=Path, required=True, help="Output directory (gets site_map.jpg + site_map.json)")
    args = parser.parse_args()

    cap = cv2.VideoCapture(str(args.video))
    if not cap.isOpened():
        sys.exit(f"Cannot open {args.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    rows = load_srt(args.srt) if args.srt else []

    index = args.frame - 1 if args.frame else int(args.at * fps)
    index = max(0, min(index, total - 1)) if total else max(0, index)
    frame = read_frame(cap, index)
    if frame is None:
        sys.exit(f"Could not read frame {index + 1} of {args.video}")
    height, width = frame.shape[:2]

    points: list[list[int]] = []
    if args.boundary:
        for text in args.boundary:
            try:
                fx, fy = (float(v) for v in text.split(","))
            except ValueError:
                sys.exit(f"--boundary needs X,Y fractions, got {text!r}")
            if not (0 <= fx <= 1 and 0 <= fy <= 1):
                sys.exit(f"--boundary values must be between 0 and 1, got {text!r}")
            points.append([round(fx * (width - 1)), round(fy * (height - 1))])
        if len(points) < 3:
            sys.exit("--boundary needs at least 3 points")
    else:
        closed = False
        window = f"define_site_map - {args.video.name}"

        def redraw() -> None:
            img = frame.copy()
            for i, (x, y) in enumerate(points):
                cv2.circle(img, (x, y), 5, (0, 255, 0), -1)
                if i:
                    cv2.line(img, tuple(points[i - 1]), (x, y), (0, 255, 0), 2)
            if closed:
                overlay = img.copy()
                cv2.fillPoly(overlay, [np.array(points, dtype=np.int32)], (0, 255, 0))
                cv2.addWeighted(overlay, 0.15, img, 0.85, 0, img)
                cv2.polylines(img, [np.array(points, dtype=np.int32)], True, (0, 255, 0), 3)
            status = "border closed - [s]ave" if closed else f"{len(points)} pts - [c]lose"
            cv2.putText(
                img,
                f"frame {index + 1} t={index / fps:.2f}s  {status}  [q]uit",
                (10, 28),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (255, 255, 255),
                2,
            )
            cv2.imshow(window, img)

        def on_mouse(event: int, x: int, y: int, _flags: int, _param: object) -> None:
            nonlocal closed
            if closed:
                return
            if event == cv2.EVENT_LBUTTONDOWN:
                points.append([x, y])
                redraw()
            elif event == cv2.EVENT_RBUTTONDOWN and points:
                points.pop()
                redraw()

        cv2.namedWindow(window)
        cv2.setMouseCallback(window, on_mouse)
        redraw()
        print(__doc__)

        while True:
            key = cv2.waitKey(50) & 0xFF
            if key in (13, 10, ord("c")):
                if len(points) < 3:
                    print("Need at least 3 points.")
                else:
                    closed = True
                    redraw()
            elif key in (ord("j"), ord("k")):
                step = int(round(0.5 * fps)) * (-1 if key == ord("j") else 1)
                new_index = max(0, min(index + step, total - 1)) if total else max(0, index + step)
                if (new := read_frame(cap, new_index)) is not None:
                    index, frame, points, closed = new_index, new, [], False
                    redraw()
            elif key == ord("s"):
                if not closed:
                    print("Close the border first (c/Enter).")
                    continue
                break
            elif key == ord("q"):
                cap.release()
                cv2.destroyAllWindows()
                sys.exit(0)

    cap.release()
    cv2.destroyAllWindows()

    meta: dict = {"reference_at_s": round(index / fps, 3), "frame_cnt": index + 1, "width": width, "height": height}
    if row := row_for_frame(rows, index + 1):
        meta["telemetry"] = {k: row[k] for k in ("lat", "lon", "rel_alt", "focal_len") if k in row}
    elif rows:
        print(f"Warning: FrameCnt {index + 1} not in {args.srt}; saving without telemetry.")

    result = {
        "schema_version": 1,
        "clip": args.video.name,
        "boundary": [[round(v, 5) for v in p] for p in polygon_px_to_fractions(points, width, height)],
        "meta": meta,
    }
    if args.identity_alignment:
        result["alignment"] = {"frame_points": CORNERS, "map_points": CORNERS}

    args.out.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(args.out / "site_map.jpg"), frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
    (args.out / "site_map.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"Wrote {args.out}/site_map.jpg and site_map.json ({len(points)} vertices)")


if __name__ == "__main__":
    main()
