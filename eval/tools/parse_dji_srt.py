#!/usr/bin/env python3
"""Read a DJI telemetry .SRT (one cue per video frame) into rows of GPS, altitude and lens data.

Usage:
  python3 eval/tools/parse_dji_srt.py DJI_0014_D.SRT            # summary
  python3 eval/tools/parse_dji_srt.py DJI_0014_D.SRT --frame 375  # one row as JSON
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

CUE_TIME = re.compile(r"(\d+):(\d+):(\d+),(\d+) -->")
FIELDS = {
    "lat": re.compile(r"\[latitude:\s*(-?[\d.]+)\]"),
    "lon": re.compile(r"\[longitude:\s*(-?[\d.]+)\]"),
    "rel_alt": re.compile(r"rel_alt:\s*(-?[\d.]+)"),
    "focal_len": re.compile(r"\[focal_len:\s*([\d.]+)\]"),
}


def parse_srt(text: str) -> list[dict]:
    """One dict per cue: frame_cnt (1-based, as in the file), t_s, and the lat/lon/rel_alt/focal_len found."""
    rows = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        frame = re.search(r"FrameCnt:\s*(\d+)", block)
        when = CUE_TIME.search(block)
        if not frame or not when:
            continue
        h, m, s, ms = (int(g) for g in when.groups())
        row = {"frame_cnt": int(frame.group(1)), "t_s": h * 3600 + m * 60 + s + ms / 1000}
        for name, pattern in FIELDS.items():
            if found := pattern.search(block):
                row[name] = float(found.group(1))
        rows.append(row)
    return rows


def load_srt(path: Path) -> list[dict]:
    return parse_srt(path.read_text(errors="replace"))


def row_for_frame(rows: list[dict], frame_cnt: int) -> dict | None:
    return next((r for r in rows if r["frame_cnt"] == frame_cnt), None)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("srt", type=Path)
    parser.add_argument("--frame", type=int, help="Print the row with this FrameCnt as JSON")
    args = parser.parse_args()

    rows = load_srt(args.srt)
    if not rows:
        sys.exit(f"No DJI telemetry cues found in {args.srt}")
    if args.frame is not None:
        row = row_for_frame(rows, args.frame)
        if row is None:
            sys.exit(f"FrameCnt {args.frame} not in {args.srt} (1..{rows[-1]['frame_cnt']})")
        print(json.dumps(row, indent=2))
        return
    lats = [r["lat"] for r in rows if "lat" in r]
    lons = [r["lon"] for r in rows if "lon" in r]
    print(f"{len(rows)} cues, FrameCnt 1..{rows[-1]['frame_cnt']}, {rows[-1]['t_s']:.1f}s")
    if lats and lons:
        print(f"lat {min(lats):.6f}..{max(lats):.6f}  lon {min(lons):.6f}..{max(lons):.6f}")


if __name__ == "__main__":
    main()
