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

## Run the eval (issue #12)

Runs the real worker on every clip against the **deployed** API and scores the alert logs against `eval/labels.csv`. There are no local defaults: the runner exits if an endpoint is missing or local.

Set in the shell or the repo `.env`:

| Variable | Value |
|---|---|
| `CORE_API_URL` | Public https URL of the deployed API |
| `WORKER_API_KEY` | The deployed worker key |
| `DATABASE_URL` | The deployed Supabase connection string (read-only use: display latency) |

One-time setup: seed the eval event (`evt_eval_demo1`, one video session and zones per clip). Regenerate it after changing `worker/zones/*.json`.

```sh
python3 eval/tools/build_eval_seed.py            # writes config/eval-event.json
cd backend && uv run python -m app.seed --config ../config/eval-event.json --skip-storage
```

Run (needs `ffprobe`, the clips in `data/footage/`, and `uv`):

```sh
uv run eval/run_eval.py                          # writes eval/results-demo1.md
uv run eval/run_eval.py --score-only eval/runs/<dir>   # re-score without re-running
```

An alert matches a label when clip and zone agree and `media_time_s` is within the label window plus or minus 2 s. Reported: recall, false alerts per 10 min of footage, detection latency (`inferred_at - captured_at`) and display latency (`first_seen_at - first_captured_at` for incidents of `--cuj-event`, default `evt_demo1`). Raw alert logs go to `eval/runs/` (gitignored). Unit tests: `python3 -m pytest eval/tests`.

## Spot-check (issue #6)

Have a second person verify **at least five** rows in `eval/labels.csv` against the video (pause at `start_s` / `end_s`, confirm a person’s feet enter the polygon in `worker/zones/<clip>.json`).

## Labelling workflow

1. Fetch or copy clips into `data/footage/`.
2. Define or adjust polygons under `worker/zones/`.
3. Optionally run `eval/tools/draft_labels.py` for suggestions.
4. Edit `eval/labels.csv` (target 15–20 events across all clips).
5. Run `validate_labels.py`.
