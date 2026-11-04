# Clip zone configs (eval / worker)

One JSON file per eval clip. Polygons use **pixel coordinates** on the encoded clip (`width` × `height` in the file). Origin is top-left.

The detection worker (#8) uses **normalized** polygons from the API; these files are ground-truth geometry for labelling and for converting to fractions when a clip is wired into a video session.

## Schema (version 1)

Each entry in `zones` is a **segment**: one polygon active on the half-open interval **`[start_s, end_s)`** (seconds in the clip). Omit `end_s` to mean “through end of clip.” Omit `start_s` to mean `0`.

Same `id` may appear on multiple segments (e.g. camera moves); intervals for a given `id` must not overlap.

```json
{
  "schema_version": 1,
  "clip": "okutama-action-01.mp4",
  "width": 848,
  "height": 480,
  "zones": [
    {
      "id": "zone_restricted_1",
      "type": "restricted",
      "start_s": 0.0,
      "end_s": 18.0,
      "reference_at_s": 5.0,
      "polygon_px": [[x, y], ...]
    },
    {
      "id": "zone_restricted_1",
      "type": "restricted",
      "start_s": 18.0,
      "reference_at_s": 22.0,
      "polygon_px": [[x, y], ...]
    }
  ]
}
```

`reference_at_s` is the frame time used when tracing the polygon (for review only).

These polygons are the zones the worker watches. The outline of the whole monitored area (the dashboard map) is drawn separately with `eval/tools/define_site_map.py`.

Convert to API fractions: `eval/tools/zone_geometry.py` → `polygon_px_to_fractions()`.

## Edit polygons

```sh
python3 eval/tools/define_polygon.py data/footage/okutama-action-01.mp4 --at 5 \\
  --out worker/zones/okutama-action-01.json
```

All clips: `./eval/footage/define-all-zones.sh`

| Key | Action |
|-----|--------|
| Left click | vertex |
| Right click / `u` | undo vertex |
| `t` | set segment `start_s` to current frame time |
| `T` | set segment `end_s` to current frame time |
| `c` / Enter | close polygon (≥ 3 points) |
| `n` | change zone id |
| `j` / `k` | scrub frame ±0.5s |
| `d` | delete last saved segment |
| `s` | save and exit |

Inactive segments are drawn dimmed at the current frame time. After changing polygons, update `eval/labels.csv`.
