# Spotter

Drone surveillance for large outdoor events. Drone footage goes through a person detector, a zone rule flags people entering a restricted area, and a supervisor gets an alert with a snapshot and decides to dispatch or dismiss.

This repo is the Demo 1 surface product for CSC491. Docs, diagrams and releases live in [dcsil/Totally-Spies](https://github.com/dcsil/Totally-Spies).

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

Folder names follow the TSADS technical spec. Components only talk through `contracts/`: the dashboard, worker and drone adapter call the API, and only the API touches the database and storage.

## Run it locally

Needs Docker and [uv](https://docs.astral.sh/uv/).

```sh
cp .env.example .env        # then fill in the change-me values
docker compose up -d
```

Each component's README gets its own setup steps as its PR lands.

## Contributing

- `main` is protected: open a PR, link the issue, get one approval.
- Never commit `.env`, footage or model weights. `.gitignore` blocks the usual file types.
- Known limitations go in `LIMITATIONS.md` as we hit them (#15).

## License

Spotter is licensed under the [GNU Affero General Public License v3.0](LICENSE). It builds on Ultralytics YOLO, which uses the same license.
