# drone-adapter

Connects a drone to Spotter. It registers the drone with the Core API, sends its video to the media gateway, and flies the tasks a supervisor sends it: "go to this GPS point, at this height, face this way, point the camera like this, and watch". A pilot watches every flight on the controller and can take over at any time.

```
DJI drone ──O4 radio── RC-N2 + Android phone running WildBridge
                         │ HTTP :8080  commands       ▲
                         │ TCP  :8081  telemetry      │ same Wi-Fi / hotspot
                         │ WHIP :8889  video ──────────┼──► MediaMTX ──RTSP──► ML worker
                         ▼                             │
                       drone-adapter (laptop) ──HTTPS──► Core API ◄── dashboard (supervisor)
```

The drone only ever talks to its controller over DJI's radio. The phone on the controller and the laptop share a network. The adapter makes every connection to the Core API itself, so the laptop can reach it over venue Wi-Fi or a 5G hotspot; nothing has to reach in to the laptop.

## How a task runs

1. A supervisor sends the drone to a watch station (`POST /v1/drones/{id}/tasks {"station_id": "north_gate"}`) or a pose. The new task cancels any open one for that drone.
2. The adapter heartbeats every second with telemetry and gets back the task the drone should be doing.
3. It checks the task against its limits, sends WildBridge's nose-forward goto (the drone faces where it flies, then turns to the heading on arrival) and the camera tilt, and reports `accepted`.
4. When telemetry shows that goto reached and the drone within 5 m (and 2 m of height) of the target, it sets the tilt again and reports `arrived`. The drone holds there and watches until it's sent elsewhere or the task is cancelled.

| What happens | What the adapter does | Task becomes |
|---|---|---|
| Supervisor cancels | Stops the drone where it is (hover) | `cancelled` |
| Supervisor sends another task | Flies the new one (WildBridge swaps the target in flight). If the new one can't start, stops the drone where it is | old one `cancelled` |
| Pilot flips AUTO/MANUAL in the app, or moves the sticks during a flight | Sends nothing more | `failed` |
| Manual override already on when a task arrives | Doesn't fly it | `rejected` (`failed` if it had already started, e.g. after an adapter restart) |
| Target above `MAX_ALTITUDE_M`, or more than `MAX_DISTANCE_FROM_HOME_M` from home, or no home point yet | Doesn't fly it | `rejected` |
| Not there within `ARRIVAL_TIMEOUT_S` | Stops the drone | `failed` |
| Adapter loses the Core API | Keeps going; WildBridge finishes the flight on its own | unchanged |
| Adapter restarts | Resumes an `accepted` task; doesn't re-fly an `arrived` one | unchanged |

The backend also refuses any pose above 120 m (the Transport Canada ceiling for basic operations), below 2 m, or with the camera above the horizon. Altitude is metres above the takeoff point, as DJI flies it.

## Run it without a drone

The simulator speaks WildBridge's protocol with a drone that flies in straight lines:

```sh
cd drone-adapter && uv sync
uv run python -m adapter.sim --speedup 5            # fake WildBridge on :8080/:8081, home at UofT
CORE_API_URL=http://localhost:8000 DRONE_AGENT_KEY=... DRONE_ID=drn_01 WILDBRIDGE_HOST=127.0.0.1 \
  uv run python -m adapter.main
curl -X POST localhost:8080/sim/manualOverride      # simulate the pilot taking over
```

For a demo or a hub machine, `scripts/supervise.py` (from the repo root) runs the adapter and worker — and optionally the simulator — and restarts each within a few seconds if it crashes:

```sh
uv run scripts/supervise.py --sim footage/walmart.json --speedup 4
```

Ctrl-C (or SIGTERM) stops the whole stack. Output per process is in `logs/`. If a crashed component left an orphaned child behind (e.g. the `uv` launcher was killed rather than the process itself), clean up with `pkill -f adapter.main` / `pkill -f worker.main` before relying on the supervisor.

## Run it with the Mini 4 Pro and RC-N2

1. **WildBridge on the phone.** Build [WildBridge](https://github.com/WildDrone/WildBridge) (MIT, pinned at `06e6bbc`; MSDK 5.17.0, which supports the Mini 4 Pro with RC-N2/N3) in Android Studio with a DJI developer app key, install it on the Android phone, and connect the phone to the RC-N2. Its successor, Lyrebird, is source-available under BUSL-1.1 (no production use until 2028), so we stay on WildBridge.
2. **In the app:** set *Drone Name* to the drone's stream path in Spotter (`drone1` for `drn_01` in the demo config). If MediaMTX isn't on the laptop running the adapter, set *WHIP server* to its `host:8889`. The adapter prints both values on start and warns if the name doesn't match.
3. **Network:** phone and laptop on the same Wi-Fi or hotspot. On the laptop, set `MEDIAMTX_HOST_IP` in `.env` to its Wi-Fi IP and start MediaMTX (`docker compose up -d mediamtx`); the phone needs TCP 8889 and UDP 8189.
4. **Settings** in `../.env` (or the environment): `CORE_API_URL`, `DRONE_AGENT_KEY` (same as the backend's), `DRONE_ID`, `WILDBRIDGE_HOST` (the phone's IP, shown in the app). Optional: `DRONE_NAME`, `DRONE_MODEL` (`DJI Mini 4 Pro` for alerts on the satellite map; see `CAMERA_HFOV_DEG`), `MAX_SPEED_MPS` (5), `MAX_ALTITUDE_M` (120), `MAX_DISTANCE_FROM_HOME_M` (500), `ARRIVAL_TIMEOUT_S` (300).
5. **Fly:** take off by hand, check the app shows AUTO, then `uv run python -m adapter.main`. Connecting to telemetry is what starts WildBridge's video, so the worker can read `rtsp://<laptop>:8554/drone1`.

Before the first real flight: test over an open field at low speed (`MAX_SPEED_MPS=2`), with the pilot's hands on the sticks, and check whether your model's obstacle avoidance stays on while WildBridge is flying it (it flies with virtual sticks). Transport Canada rules still apply: the pilot keeps the drone in sight and is responsible for the flight.

## Watch stations

Stations are per event: `PUT /v1/events/{event_id}/stations/{id}` with `name`, `latitude`, `longitude`, `altitude_m`, `heading_deg` (0 north, 90 east) and `gimbal_pitch_deg` (0 level, -90 straight down), or a `stations` list in the seed config. Editing a station never moves a drone already sent there: tasks copy the pose.

## Not done yet

- No dashboard controls: stations and tasks are API calls for now.
- The adapter runs on a laptop beside the phone. Running it on the phone itself (inside a WildBridge fork) would drop the laptop and let a drone work over cellular alone.
- No venue geofence polygon; the limits are a radius from home and an altitude.
- Mavic and Matrice: same WildBridge app and adapter (MSDK v5 supports Mavic 3 Enterprise, M30, M300/M350, M4), but only the simulator has been run so far, no aircraft.

## Develop

```sh
uv run pytest -q          # against the simulator, about 15 s
uv run ruff check . && uv run ruff format --check .
```
