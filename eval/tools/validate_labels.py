#!/usr/bin/env python3
"""Sanity-check eval/labels.csv against worker/zones/*.json and local footage."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from zone_geometry import (  # noqa: E402
    known_zone_ids,
    load_clip_config,
    validate_zone_config,
    zone_active_throughout_breach,
)

LABELS = ROOT / "eval" / "labels.csv"
ZONES_DIR = ROOT / "worker" / "zones"
FOOTAGE = ROOT / "data" / "footage"


def clip_duration(path: Path) -> float | None:
    if not path.is_file():
        return None
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def main() -> None:
    if not LABELS.is_file():
        sys.exit(f"missing {LABELS}")

    rows = list(csv.DictReader(LABELS.open()))
    if rows and not 15 <= len(rows) <= 20:
        print(f"expected 15–20 labels, got {len(rows)}", file=sys.stderr)
        sys.exit(1)

    errors: list[str] = []
    configs: dict[str, dict] = {}

    for zone_path in sorted(ZONES_DIR.glob("*.json")):
        cfg = load_clip_config(zone_path)
        clip = cfg.get("clip") or zone_path.stem
        dur = None
        video = FOOTAGE / clip if clip.endswith(".mp4") else FOOTAGE / f"{clip}.mp4"
        if video.is_file():
            dur = clip_duration(video)
        errors.extend(f"{zone_path.name}: {e}" for e in validate_zone_config(cfg, dur))
        configs[Path(clip).stem] = cfg

    for row in rows:
        clip = row["clip"]
        stem = Path(clip).stem
        zone_path = ZONES_DIR / f"{stem}.json"
        if not zone_path.is_file():
            errors.append(f"missing zone config for {clip}")
            continue
        cfg = configs.get(stem) or load_clip_config(zone_path)
        zone_ids = known_zone_ids(cfg)
        zid = row["zone_id"]
        if zid not in zone_ids:
            errors.append(f"{row['event_id']}: unknown zone_id {zid}")
        start = float(row["start_s"])
        end = float(row["end_s"])
        if end <= start:
            errors.append(f"{row['event_id']}: end_s must be > start_s")
        video = FOOTAGE / clip
        dur = clip_duration(video) if video.is_file() else None
        if dur is not None and end > dur + 0.05:
            errors.append(f"{row['event_id']}: end_s {end} > clip duration {dur:.2f}")
        if zid in zone_ids and not zone_active_throughout_breach(cfg, zid, start, end, dur):
            errors.append(
                f"{row['event_id']}: zone {zid} has no active geometry for part of [{start}, {end}]"
            )

    ids = [r["event_id"] for r in rows]
    if len(ids) != len(set(ids)):
        errors.append("duplicate event_id values")

    if errors:
        for e in errors:
            print(e, file=sys.stderr)
        sys.exit(1)
    if rows:
        print(f"OK: {len(rows)} labels validated")
    else:
        print("OK: no labels yet (zone configs checked)")


if __name__ == "__main__":
    main()
