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
