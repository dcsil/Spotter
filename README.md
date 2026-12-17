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
