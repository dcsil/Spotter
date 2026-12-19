# ml-workers

Detection worker (#8). Reads the drone stream, finds people with YOLO + ByteTrack, and reports zone breaches to the Core API. It never touches the database or storage.

```
stream → YOLO + ByteTrack → feet inside a zone for 3 frames → POST /v1/detections (JSON + snapshot)
```

## Run it

Runs on the host, not in Docker, so it can use the GPU. Needs the API and the stream running (`docker compose up -d`, see `media/README.md`).

```sh
cd ml-workers
uv sync
uv run python -m worker.main
```

It reads `WORKER_API_KEY` from the repo `.env`. Other settings, from the environment or `ml-workers/.env`:

| Variable | Default | |
|---|---|---|
| `VIDEO_SOURCE_URL` | required | RTSP URL of the stream, or a file path (eval) |
| `VIDEO_SESSION_ID` | `drone1` | Which video session's zones to watch |
| `CORE_API_URL` | required | Public https URL of the Core API |
| `ZONES_FILE` | off | Eval only, files only: `worker/zones/<clip>.json`. Time-segmented pixel zones replace the API polygons; zone ids are `<VIDEO_SESSION_ID>-<zone id>` and must exist in the API. |
| `DEVICE` | `cpu` | `mps` on Apple Silicon, `0` for the first CUDA GPU |
| `MODEL_PATH` | `yolo11n.pt` | Model weights. The base model downloads itself on first run, but it does not detect people in straight-down drone footage — use the DroneCrowd fine-tune (#33) for drone viewpoints: `scripts/fetch_models.sh` downloads two from the `models-v1` release into `data/dronecrowd/`: `topdown-overnight.pt`, the night model and the default in `.env.example` (eval/results-demo4.md), and `topdown-s.pt`, better on dense daytime crowds (78% on held-out DroneCrowd scenes, eval/results-demo2.md). Set `MODEL_PATH=../data/dronecrowd/topdown-overnight.pt` |
| `IMGSZ` | `1280` | Inference size. Use `1920` with the DroneCrowd fine-tune: it was trained on full-resolution crops |
| `FRAME_STRIDE` | `3` | Files only: run the model on every Nth frame. Live streams always use the newest frame. |
| `ALERT_LOG` | off | Append each detection as a JSON line, for the eval (#12) |

For the eval, run on a clip file. It processes the clip once, sends everything, and exits; detections carry `media_time_s`. Eval detections are real: they become incidents in whichever API `CORE_API_URL` points at.

```sh
mkdir -p ../eval/runs
VIDEO_SOURCE_URL=../data/footage/okutama-2.1.1-1080p.mp4 ALERT_LOG=../eval/runs/alerts.jsonl uv run python -m worker.main
```

The full eval (every labelled clip, scoring, results file) is one command from the repo root: `uv run eval/run_eval.py`. See `eval/README.md`.

## How a breach is decided

- A person's position is the bottom-centre of their box (their feet), as a fraction of the frame.
- A zone with a ground outline is tested on the ground: the feet are placed with the drone's pose (see `camera.py`) and checked against the outline, so the zone stays put when the drone moves. With no fresh pose the zone is skipped (logged once); zones with only a frame outline keep using the frame. The worker re-reads the zones about every 2 s, so a zone drawn or edited on the dashboard is watched without a restart (`ZONES_FILE` runs are fixed).
- Feet inside a zone for 3 processed frames in a row is a breach. Leaving the zone resets the count.
- The same person in the same zone alerts at most every 30 s. The API folds repeats within 60 s into the same incident, so someone who stays in the zone is one incident with a growing count.
- Tracking uses `worker/bytetrack.yaml`, tuned so a person keeps the same ID more often (about half the ID switches of the default on our clips).
- Snapshots show the zone outline (for a ground zone, projected into the frame with the pose at that moment) and the person's box. Each alert also sends a close-up: the box plus padding, scaled so the shorter side is at least 200 px, cut from the raw frame before those lines are drawn. A crowd uses the clearest person. Nothing here is an identity feature.

## When things go wrong

- **Slow model:** a reader thread keeps only the newest frame, so the worker skips frames instead of falling behind the stream.
- **API slow or down:** detections are sent in the background and retried for about a minute with the same `detection_id` (the API drops duplicates), so watching never pauses. Rejections (4xx) aren't retried.
- **Wrong key or session id:** the worker stops with a message instead of retrying.
- **Restart:** track IDs get a random per-run offset, so a new run's track 7 isn't folded into the last run's track 7.
- **Crash:** Docker cannot reach the Mac GPU, so the worker is not containerised. `scripts/supervise.py` (run from the repo root) keeps it and the drone adapter running instead: it restarts either process about 3 s after it exits (never more than 10 s, even if it keeps crashing), and Ctrl-C or SIGTERM stops everything together. Per-process output lands in `logs/<component>.log`. To include the footage simulator: `uv run scripts/supervise.py --sim footage/walmart.json`.

Measure latency with the worker's own timestamps (`captured_at` to `inferred_at`, then the API's `created_at` on the same machine). Docker on a Mac can run a few seconds off the host clock.

The detection payload is `contracts/detection-event.v1.schema.json`; a test checks the worker's messages against it.

## Tests

```sh
uv run pytest && uv run ruff check . && uv run ruff format --check .
```
