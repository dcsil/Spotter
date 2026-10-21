# Eval labelling tools

Optional helpers; install deps in a local venv:

```sh
python3 -m venv .venv && source .venv/bin/activate
pip install ultralytics opencv-python-headless
```

| Script | Purpose |
|--------|---------|
| `define_polygon.py` | Draw zone segments (`start_s`/`end_s`) on a frame → `worker/zones/<clip>.json` |
| `zone_geometry.py` | Interval resolver + helpers (used by other tools) |
| `draft_labels.py` | YOLO + zone rule at each `t` → stdout CSV rows to review |
| `merge_draft_labels.py` | Pipe draft stdout to merge per-track fragments (`gap` arg, default 1s) |
| `validate_labels.py` | Check labels vs zone segments and clip duration |

Draft output is **not** ground truth. Every row in `eval/labels.csv` should be verified in a player (VLC, ffplay) before merge.
