#!/usr/bin/env python3
"""Generate config/eval-event.json from worker/zones/*.json.

One video session per clip (`eval-<clip stem>`) and one zone per zone id, named `<session>-<zone id>`.
The API only stores one static polygon per zone, so the first segment is used; the worker takes
the real time-segmented geometry from ZONES_FILE during an eval run.

  python3 eval/tools/build_eval_seed.py
"""

from __future__ import annotations

import json
from pathlib import Path

from zone_geometry import load_clip_config, polygon_px_to_fractions

ROOT = Path(__file__).resolve().parents[2]
ZONES_DIR = ROOT / "worker" / "zones"
OUT = ROOT / "config" / "eval-event.json"
EVENT_ID = "evt_eval_demo1"
DRONE_ID = "drn_eval"


def build() -> dict:
    sessions: list[dict] = []
    zones: list[dict] = []
    for path in sorted(ZONES_DIR.glob("*.json")):
        cfg = load_clip_config(path)
        stem = Path(cfg.get("clip") or path.stem).stem
        session_id = f"eval-{stem}"
        sessions.append({"id": session_id, "drone_id": DRONE_ID, "stream_path": f"eval/{stem}"})
        seen: set[str] = set()
        for z in cfg["zones"]:
            if z["id"] in seen:
                continue
            seen.add(z["id"])
            polygon = [[round(x, 4), round(y, 4)] for x, y in polygon_px_to_fractions(z["polygon_px"], cfg["width"], cfg["height"])]
            pin = {
                "x": round(sum(p[0] for p in polygon) / len(polygon), 4),
                "y": round(sum(p[1] for p in polygon) / len(polygon), 4),
            }
            zones.append(
                {
                    "id": f"{session_id}-{z['id']}",
                    "video_session_id": session_id,
                    "name": f"{stem} {z['id']}",
                    "type": z.get("type", "restricted"),
                    "polygon": polygon,
                    "pin": pin,
                }
            )
    return {
        "event": {"id": EVENT_ID, "name": "Spotter eval (Demo 1)", "map_image_ref": None},
        "drones": [{"id": DRONE_ID, "name": "Eval replay", "model": "Replayed eval clips"}],
        "video_sessions": sessions,
        "zones": zones,
    }


if __name__ == "__main__":
    OUT.write_text(json.dumps(build(), indent=2) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}")
