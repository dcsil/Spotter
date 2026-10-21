# Eval footage

Clips live under `data/footage/` (gitignored). This folder documents how to fetch the **same** files the labels reference in `eval/labels.csv` and `worker/zones/*.json`.

## Manifest

`clips_manifest.csv` lists every clip id, filename, and upstream source.

| Clip | Source |
|------|--------|
| `okutama-action-01.mp4` | Okutama-Action test video **2.1.1** (excerpt) |
| `okutama-action-02.mp4` | Okutama-Action test video **2.2.1** (excerpt) |
| `pexels-36673526-crosswalk.mp4` | [Pexels 36673526](https://www.pexels.com/video/36673526/) |
| `pexels-37695137-courtyard.mp4` | [Pexels 37695137](https://www.pexels.com/video/37695137/) |

## Quick fetch (Pexels)

1. Create a free API key at https://www.pexels.com/api/
2. Add to `.env`: `PEXELS_API_KEY=...`
3. From repo root:

```sh
chmod +x eval/footage/fetch-clips.sh
./eval/footage/fetch-clips.sh
```

## Okutama-Action (manual)

The Okutama dataset is not redistributed in this repo. Download from https://okutama-action.org/ (test set 720p or 4K).

Create the two eval excerpts with ffmpeg (timestamps chosen to match the checked-in labels):

```sh
mkdir -p data/footage
# From Okutama test 2.1.1.mp4 (~34s usable segment)
ffmpeg -y -ss 0 -t 33.833 -i /path/to/Okutama-Action/2.1.1.mp4 \
  -an -vf scale=848:480 -c:v libx264 -preset veryfast data/footage/okutama-action-01.mp4

# From Okutama test 2.2.1.mp4
ffmpeg -y -ss 0 -t 40.64 -i /path/to/Okutama-Action/2.2.1.mp4 \
  -an -vf scale=848:480 -c:v libx264 -preset veryfast data/footage/okutama-action-02.mp4
```

If your source files differ slightly, re-run `eval/tools/define_polygon.py` and relabel; keep `width`/`height` in the zone JSON aligned with the encoded clip.

## Define zone polygons (all clips)

Interactive UI per file; uses `python3` on macOS:

```sh
chmod +x eval/footage/define-all-zones.sh
./eval/footage/define-all-zones.sh
```

Optional reference time (seconds) for the first frame shown: `AT=10 ./eval/footage/define-all-zones.sh`

Single clip:

```sh
python3 eval/tools/define_polygon.py data/footage/okutama-action-01.mp4 --at 10 \
  --out worker/zones/okutama-action-01.json
```

## Verify

```sh
ffprobe -v error -select_streams v:0 \
  -show_entries stream=width,height,duration -of csv=p=0 data/footage/*.mp4
```

Expected:

- `okutama-action-01`: 848×480, ~33.8s  
- `okutama-action-02`: 848×480, ~40.6s  
- `pexels-36673526-crosswalk`: 1080×1920, ~11.0s  
- `pexels-37695137-courtyard`: 1080×1920, ~32.5s  
