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
| `define_site_map.py` | Draw the monitored-area border on a hover frame → `site_map.jpg` + `site_map.json` (optional `--srt` adds GPS/altitude for that frame; `--identity-alignment` maps alerts 1:1 from that view) |
| `upload_site_map.py` | `PUT` that folder to a video session on the Core API (run from `ml-workers`, needs `httpx`) |
| `parse_dji_srt.py` | Read a DJI telemetry `.SRT` (GPS, altitude, focal length per frame) |
| `trace_site_map.py` | Optional, for debugging or a quick mock only: trace a nadir still or clip frame (`--at 0`) into a site-map SVG. **`--mode map`** (Lab oversegment + merge to **`--target-regions`**, default 6) favors few zone borders; **`--mode regions`** is the older k-means + optional road. Shapes: `--shape rect\|rotrect\|hull\|poly`; **`--box`** for hand-placed rectangles; compare presets with `compare_trace_presets.py` → `eval/.scratch/compare/` |

Draft output is **not** ground truth. Every row in `eval/labels.csv` should be verified in a player (VLC, ffplay) before merge.

Site map border vs detection zones: `define_polygon.py` draws the zones the worker watches (on the video frame); `define_site_map.py` draws the outline of the whole monitored area on the reference frame the dashboard shows as the map. Workflow:

```sh
python3 eval/tools/define_site_map.py data/footage/hover.mp4 --at 12 --srt data/footage/hover.SRT \
  --identity-alignment --out data/site-maps/hover
cd ml-workers && uv run python ../eval/tools/upload_site_map.py ../data/site-maps/hover \
  --api http://localhost:8000 --event evt_demo1 --session drone1
```
