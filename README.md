# Spotter

Crowd safety from the air. A drone streams video to a laptop at the venue, and Spotter detects the people in it. When someone walks into a closed zone, or an area holds more people than its limit, a supervisor gets an alert pinned on a satellite map with a snapshot, and confirms or dismisses it.

Spotter is a CSC491 capstone project at the University of Toronto, now in beta. The public beta site is [beta.totallynotspying.ca](https://beta.totallynotspying.ca). See [LIMITATIONS.md](LIMITATIONS.md) for what it can't do yet.

## Layout

| Folder | What lives there | Issue |
|---|---|---|
| `backend/` | FastAPI Core API: auth, events and zones, incidents, supervisor decisions | #9, #10 |
| `ml-workers/` | Detection worker: reads the stream, YOLO + ByteTrack, zone breach rule | #8 |
| `frontend/` | Supervisor dashboard (React + TypeScript) | #11 |
| `drone-adapter/` | Drone adapter: registers a DJI drone (via WildBridge), routes its video, flies the tasks it's sent | — |
| `media/` | Media Gateway (MediaMTX) config and clip replay | #7 |
| `contracts/` | OpenAPI spec and the detection-event JSON schema | #8, #10 |
| `config/` | Demo event, drones and zones loaded by the seed script | #6, #9 |
| `eval/` | Ground-truth labels and the eval harness | #6, #12 |
| `site/` | Public beta docs (Astro Starlight), hosted at beta.totallynotspying.ca | #128 |

Folder names follow the TSADS technical spec. Components only talk through `contracts/`: the dashboard, worker and drone adapter call the API, and only the API touches the database and storage.

## First-time setup

Needs Docker Desktop, [uv](https://docs.astral.sh/uv/), and ffmpeg (`brew install ffmpeg` on a Mac). No Node: the dashboard ships as a Docker container. Everything runs on your machine — the one cloud dependency is Supabase, used only for sign-in.

**1. Clone and configure.**

```sh
git clone https://github.com/dcsil/Spotter.git && cd Spotter
cp .env.example .env
```

In `.env`: set `WORKER_API_KEY` and `DRONE_AGENT_KEY` to random secrets (`openssl rand -hex 32` each). Everything else the worker and adapter need (`CORE_API_URL`, `VIDEO_SOURCE_URL`, `DRONE_ID`, `WILDBRIDGE_HOST`, `MODEL_PATH`, …) already carries the right value for the local simulator in `.env.example`. `DATABASE_URL`/`DIRECT_URL` ship commented out, so the backend uses the local Postgres container; set them only for a deployed database.

**2. Sign-in (Supabase).** Spotter verifies logins against a Supabase project; a free one takes a few minutes:

1. At [supabase.com](https://supabase.com), create an account and a new project (any region; remember the database password, though you won't need it).
2. In **Authentication → Users**, click **Add user**, enter the email and password you want to sign in with, and enable **Auto Confirm User**.
3. In **Project Settings → API**, copy the **Project URL** into `SUPABASE_URL` and the **publishable key** into `SUPABASE_PUBLISHABLE_KEY` in `.env`. Update `SUPABASE_JWKS_URL` so its host matches the project URL.
4. Set `SUPERVISOR_EMAIL` in `.env` to the email you added (comma-separate several if a team signs in).

If login later answers "Supabase authentication is not configured", the URL or publishable key is missing or wrong.

**3. Start the backend stack.**

```sh
docker compose up -d
curl localhost:8000/health     # expect {"status":"ok"} once the backend has migrated and seeded
```

This starts Postgres, snapshot storage, the API, the dashboard (http://localhost:5173) and the media gateway. If port 8000 or 5432 is already taken, set `BACKEND_PORT`/`POSTGRES_PORT` in `.env` (match `VITE_API_URL` if you move the API).

The clip-replay service is deliberately not started: it publishes the same `drone1` stream the simulator uses in step 6, and the two collide. To replay a clip instead of flying the simulator, start it explicitly with `docker compose --profile clip up -d replay` (and don't run the simulator at the same time).

**4. Footage.** Download the four drone clips and their `.SRT` telemetry files from the shared drive folder — https://drive.google.com/drive/folders/1Ascl2ifEeg63tz4g1UAWUU2rI1GRSKxG — into a folder named exactly `Walmart Drone footage ` at the repo root. Filenames must stay as they are: `drone-adapter/footage/walmart.json` references them, and each clip needs its `.SRT` beside it. The simulator refuses to start without both.

**5. Model weights.**

```sh
./scripts/fetch_models.sh
```

This downloads two DroneCrowd fine-tunes and checks their sha256. A fresh `.env` already points `MODEL_PATH` and `IMGSZ` at `topdown-overnight.pt`, the night model: it finds the people in our recorded night flights and caught 4 of 4 walk-ins in eval/results-demo4.md. `topdown-s.pt` is better on dense daytime crowds (78% against 42% on held-out scenes, eval/results-demo2.md) but finds almost no one in our night footage. The base YOLO model detects nothing in straight-down drone footage.

**6. Fly.** The supervisor keeps the detection worker and drone adapter running, restarting either within seconds if it crashes:

```sh
uv run scripts/supervise.py --sim footage/walmart.json --speedup 4 -- --publish rtsp
```

`--publish rtsp` sends the simulator's video over TCP. The default, WebRTC, drops packets inside Docker on a Mac.

Per-process output is in `logs/`; Ctrl-C stops everything.

**7. Your first alert.** Open http://localhost:5173 and sign in with the user from step 2. Then: **Controls → Zones** and draw a restricted zone on the map near a station; **Controls → Fleet**, pick the drone and fly it to that station (the feed follows it); when a person stands inside your zone for a moment, the Alerts pill pulses red — open it, see the breach pinned on the map with a snapshot, and confirm or dismiss it.

Note: the Zones/Fleet controls ship with the dashboard fleet-controls PR — until it merges, sending the drone to a station is an API call (`POST /v1/drones/drn_01/tasks` with the station as the target, see `drone-adapter/README.md`).

## Contributing

- `main` is protected: open a PR, link the issue, get one approval.
- Never commit `.env`, footage or model weights. `.gitignore` blocks the usual file types.
- Known limitations go in `LIMITATIONS.md` as we hit them (#15).

## License

Spotter is licensed under the [GNU Affero General Public License v3.0](LICENSE). It builds on Ultralytics YOLO, which uses the same license.
