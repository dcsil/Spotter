# media

Video source adapter for Demo 1. We have no drones, so a real drone clip is replayed as a live RTSP stream, and the worker reads the stream exactly as it would read a live feed.

```
data/footage/<clip>  →  replay (ffmpeg, loops)  →  mediamtx  →  rtsp://localhost:8554/drone1  →  worker
```

## Run it

Put clips in `data/footage/` (never committed; ask the team for the shared folder), then:

```sh
docker compose up -d mediamtx replay
```

Open `rtsp://localhost:8554/drone1` in VLC (File → Open Network) to check it.

## Prepare a clip

Drone feeds are 1080p and the worker can't keep up with 4K, so convert 4K clips once:

```sh
docker run --rm -v "$PWD/data/footage:/f" linuxserver/ffmpeg:7.1.1 -i /f/okutama-2.1.1.mp4 \
  -an -vf scale=1920:-2 -c:v libx264 -preset veryfast -x264-params asm=0 -g 30 /f/okutama-2.1.1-1080p.mp4
```

`asm=0` avoids a crash in Docker on Apple M4/M5.

## Switch clips

Set `CLIP` in `.env` to any file in `data/footage/` and restart the replay:

```sh
docker compose up -d replay
```

The worker never changes: it only knows `VIDEO_SOURCE_URL`. A live drone later replaces the `replay` service and nothing else.

## Dashboard video (HLS)

MediaMTX also serves every path as HLS on port 8888, so the dashboard and the worker watch the same stream:

```
http://localhost:8888/drone1/index.m3u8
```

The dashboard plays its first video session's `stream_path` from `VITE_HLS_URL` (default `http://localhost:8888`) and falls back to the demo clip (`VITE_LIVE_FEED_URL`) when the stream isn't published or stops. HLS adds a few seconds of delay, so the picture lags the alert slightly; open the zone editor against the satellite map, not the video, for exact placement. Running the dashboard locally (`npm run dev` in `frontend/`) needs nothing else: no CloudFront or S3.
