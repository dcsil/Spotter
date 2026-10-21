# eval

Ground-truth labels and (later) the eval harness (#12). Footage labelling is #6.

## Files to commit

| Path | Role |
|------|------|
| `eval/labels.csv` | Breach windows: `clip`, `event_id`, `start_s`, `end_s`, `zone_id` |
| `worker/zones/*.json` | Restricted-zone polygons in **pixel** coordinates; each segment has `[start_s, end_s)` |
| `eval/footage/` | Manifest + fetch script (no video) |

Never commit `data/footage/*.mp4` (see root `.gitignore`).

## Get the clips

```sh
./eval/footage/fetch-clips.sh   # Pexels; needs PEXELS_API_KEY in .env
```

Okutama excerpts are manual — see [eval/footage/README.md](footage/README.md).

## Validate

```sh
python eval/tools/validate_labels.py
```

## Spot-check (issue #6)

Have a second person verify **at least five** rows in `eval/labels.csv` against the video (pause at `start_s` / `end_s`, confirm a person’s feet enter the polygon in `worker/zones/<clip>.json`).

## Labelling workflow

1. Fetch or copy clips into `data/footage/`.
2. Define or adjust polygons under `worker/zones/`.
3. Optionally run `eval/tools/draft_labels.py` for suggestions.
4. Edit `eval/labels.csv` (target 15–20 events across all clips).
5. Run `validate_labels.py`.
