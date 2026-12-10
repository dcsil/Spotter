# Footage simulator

`adapter.footage_sim` is a fake WildBridge that streams real drone footage. The adapter connects to it exactly as it would to the app on a phone. One drone, starting over the home point:

- **On a station:** the video loops that station's clip. GPS and height in the telemetry follow the clip's DJI `.SRT` frame by frame.
- **Flying:** an "IN FLIGHT" card with the destination and the metres to go.
- **Elsewhere:** a "HOVERING" card.
- **Estimated:** camera straight down unless told otherwise, heading as commanded, 19 satellites, battery draining over about 30 minutes.
- **Video, as the real app sends it:** it starts when the adapter connects to telemetry, and goes over WebRTC (WHIP) to `http://<that machine>:8889/<drone name>/whip`, or to `--whip-server`. MediaMTX sees an ordinary WebRTC publisher; the worker reads it over RTSP as from a real drone.

`walmart.json` is the site: a home point, plus 4 stations at the spots where their clips start.

| Station id | Name | Clip | From home |
|---|---|---|---|
| `front_lot` | Front lot | `DJI_20261106220545_0001_D` | 238 m, 69.5 m up |
| `far_lot` | Far lot | `DJI_20261128191852_0008_D` | 208 m, 75.1 m up |
| `store_side` | Store side | `DJI_20261128192246_0009_D` | 227 m, 77.0 m up |
| `main_entrance` | Main entrance | `DJI_20261128192526_0010_D` | 258 m, 77.0 m up |

## Before the first run

1. **Footage.** It isn't in git (about 19 GB). Download it from the team's Google Drive folder into `Walmart Drone footage ` at the repo root. The folder name ends in a space. You need the four clips above, each `.MP4` with its `.SRT`; the `.LRF` files aren't used. The folder is gitignored.
2. **ffmpeg 8 or newer**, which has the WHIP output (`brew install ffmpeg`). Check with `ffmpeg -muxers | grep whip`.
3. **`uv sync`** in `drone-adapter/`. There are no new dependencies.
4. **Backend settings** in the root `.env`: `DRONE_AGENT_KEY`, any secret of at least 32 characters. The adapter uses the same value. Nothing else: the seed already has drone `drn_01` with video session `drone1`, and the Mini 4 Pro's field of view is the default `CAMERA_HFOV_DEG`.

## Run it

```sh
# 1. Backend and MediaMTX. Not the replay service: it also publishes drone1.
docker compose up -d db storage backend mediamtx

# 2. Once per database: save the 4 stations on the demo event. Needs a supervisor token.
TOKEN=$(curl -s -X POST localhost:8000/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"<supervisor email>","password":"<password>"}' | jq -r .access_token)
cd drone-adapter
CORE_API_URL=http://localhost:8000 SUPERVISOR_TOKEN=$TOKEN \
  uv run python -m adapter.footage_sim footage/walmart.json --put-stations evt_demo1

# 3. The fake drone. Keep it running. --speedup flies faster than real time.
uv run python -m adapter.footage_sim footage/walmart.json --speedup 4    # add --encoder h264_videotoolbox on a Mac
# Add --clock to stamp the local time (HH:MM:SS.mmm) in the top-left corner, to measure the delay to the dashboard.

# 4. The adapter, in another terminal, set up as for a real drone.
CORE_API_URL=http://localhost:8000 DRONE_AGENT_KEY=<same as the backend> DRONE_ID=drn_01 \
  DRONE_MODEL="DJI Mini 4 Pro" WILDBRIDGE_HOST=127.0.0.1 uv run python -m adapter.main

# 5. Send the drone to a station. There are no dashboard buttons yet.
curl -X POST localhost:8000/v1/drones/drn_01/tasks -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"station_id":"far_lot"}'
```

The video shows the in-flight card, then the Far lot clip once the task is `arrived`. To check it without the worker, run `ffplay rtsp://localhost:8554/drone1`. The worker reads it with `VIDEO_SOURCE_URL=rtsp://localhost:8554/drone1` and `VIDEO_SESSION_ID=drone1`.

`--print-stations` prints the stations as JSON instead of saving them, for example to add them to a seed config.

## Things that trip people up

- **The replay service must be off.** It publishes `drone1` too, and the two streams collide.
- **Against the AWS backend:** set `CORE_API_URL` to it, and use its `DRONE_AGENT_KEY` and a supervisor token from it. The simulator, the adapter and MediaMTX still run on the laptop.
- **No MediaMTX config change is needed.** MediaMTX in Docker offers its container address first, which ffmpeg can't reach from the host. The simulator relays the WHIP exchange and points ffmpeg at the address it used to reach MediaMTX.
- **`uv run` fails to start** after a repo folder was renamed: delete `drone-adapter/.venv` and run `uv sync` again.

## Limits

- Headings were measured by matching each clip to satellite imagery at the 64 degree field of view: `front_lot` 219 and `main_entrance` 307 from landmarks (planter islands and cart corrals), `store_side` 308 from its rows and store wall. `far_lot` 130 comes from matching the lot's edges only, so treat it as approximate. After changing a heading, run `--put-stations` again so the saved stations pick it up.
- The Nov 6 clip (0001) and the Nov 28 clips (0008–0010) took off from different spots, so their heights aren't measured from the same ground. The home point is where clip 0004 lands.
- Clips 0002 and 0003 film the same spot as 0001, and in 0004 the drone flies off and lands, so none of them is a station.
