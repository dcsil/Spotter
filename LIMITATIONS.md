# Known limitations

This file tracks deliberate simplifications and open gaps in the beta. See #15.

## Not in the beta

- Spotter runs from source with Docker Compose. There is no installer or packaged desktop app.
- Alerts only appear in the dashboard. Nothing is sent by text message, email or push notification.
- The dashboard shows one event, set when it is built (`VITE_EVENT_ID`). Past events and their alerts can't be browsed from it.
- There is no error tracking, and nobody is alerted when a component stops. The deployed API logs to CloudWatch; the worker and drone adapter log to their terminal.

## Data tier / schema (#9)

- Seeded zones are drawn as frame fractions (0..1). Zones a supervisor draws on the satellite map are ground outlines (`geo_polygon`, stored as JSON, not PostGIS) and are the ones that follow the ground when the drone moves.
- `config/demo-event.json` contains a placeholder restricted-zone polygon for the Okutama-Action clip. Real polygons come from the footage labelling in #6.
- `event.map_image_ref` is unused by the dashboard; maps are per video session (sample SVGs in `frontend/public/maps/`).
- No application `user` table yet; Supabase Auth owns user accounts and `decided_by` stores the verified Supabase user UUID.

## Crowding and site maps (#35)

- The map landmarks in `config/demo-event.json` are placeholders for the static fallback maps: they copy frame positions straight onto the map, so their `map_point` values are not real positions. Real landmarks come with an uploaded site map (`PUT .../site-map` with `alignment`, picked with the `eval/tools` site map tools). Map placement (M1) needs an uploaded map with its alignment.
- Uploading a site map without an alignment shows the photo and border but no alert dots until an alignment is uploaded. The previous alignment is dropped because its landmarks belong to the old image.
- The alignment is fixed for each video session, so it is only accurate while the drone hovers in one spot. A drone that moves needs camera pose or per-frame alignment.
- Crowding folds by zone with no time limit while it continues. A crowd the supervisor dismissed stays dismissed while the zone remains over capacity, even if the crowd grows. Breaches already behaved this way per track.
- `people_count` and `map_point` show the latest detection. Their history is only kept in `detection` rows.
- The static fallback maps are bundled with the dashboard, so changing one needs a frontend deploy. Uploaded site maps (S3) don't.
- Ingest locks the zone row before uploading the snapshot (from #10). If snapshot storage hangs, later detections on that zone queue behind it. We found this while testing #35 against a failing local SeaweedFS.

## API (#10)

- Supervisors are the comma-separated emails in `SUPERVISOR_EMAIL` (`.env`); other Supabase users cannot access supervisor endpoints. Broader organization/event roles are not implemented.
- The backend login proxy returns a Supabase access token but does not implement refresh/logout endpoints. Sign in again when it expires, or use Supabase client session management.
- JWT verification uses Supabase asymmetric signing keys (ES256/RS256); legacy shared-secret signing is not supported. Already-issued tokens remain valid until expiry unless signing keys are revoked.
- Snapshot storage remains configured separately from the database; switching PostgreSQL to Supabase does not migrate JPEG objects.

## Dashboard (#11)

- The site map is the reference hover frame a supervisor uploaded per video session (`eval/tools/define_site_map.py`), with the monitored-area border drawn by hand, or a sample SVG in `frontend/public/maps/` when none was uploaded. It is a fixed picture: it does not show where the drone is, and `map_point` dots only stay right while the camera is near the pose used for the 4-point alignment.
- The border and the GPS/altitude read from the DJI SRT are stored as given. The SRT does not change the border, and the border is in image fractions, not ground coordinates. The SRT from our drones has no gimbal angles, so a ground outline can't be computed from it.
- `--identity-alignment` assumes the live stream starts from the same view as the reference frame. If it doesn't, alert dots land in the wrong place until the alignment is redone.
- Real alerts need a worker-sent `map_point` (and session alignment) for map dots; without it the dashboard falls back to the zone pin.
- The dashboard signs in via `POST /v1/auth/login` (Supabase-backed proxy); the UI stores the token in session storage and does not refresh it automatically.
- The alert feed polls every 1.5 s instead of pushing updates.
- The close-up is cut from the frame the worker decoded, then scaled so its shorter side is at least 200 px. On the 1080p live path a person at 77 m is only a few pixels across, so the enlargement stays soft. A crowd shows the highest-confidence person. Alerts saved before this have no close-up.

## Detection worker (#8)

- The default model (`yolo11n.pt`, trained on COCO) finds no people in straight-down footage. Straight-down crowds need our DroneCrowd fine-tune, set with `MODEL_PATH`. `./scripts/fetch_models.sh` downloads its weights from the `models-v1` release.
- The default model (`topdown-overnight.pt`) is the one that finds people in our night flights, but it is weaker on dense crowds: 42% of held-out DroneCrowd frames within ±20% of the count, against 78% for `topdown-s.pt`. `topdown-s.pt` finds almost no one in our night footage (0.1 people per frame on the Main entrance clip, against 17 for the night model). One worker runs one model, so pick it for the footage.
- Ultralytics YOLO is AGPL-3.0, so Spotter is too (see `LICENSE`). A closed-source build would need an Ultralytics licence or an Apache-2.0 model such as YOLOX.
- Frame-outline zones (seeded, and every zone on a replay) still drift when the drone moves. Ground zones need a fresh drone pose (under 3 s old); without one they are not watched, and the worker logs it once per zone.
- A ground zone is only watched where the camera sees the ground: the part outside the view, above the horizon or beyond 1 km is not. The snapshot outline is projected with the pose at the time of the alert, so edges behind the camera are left out.
- Zone edits and deletes reach the worker within about 2 s. Deleting a zone keeps it in the database (incidents refer to it); a seeded zone a supervisor deleted stays deleted when the API is re-seeded.
- The seed resets name, type and capacity of seeded zones to `config/demo-event.json` when the API restarts. A zone drawn on the map is never touched by it.
- The footage simulator's stations all face north (heading 0) except `store_side`, whose heading (308) was measured against satellite imagery. Ground zones drawn from the other stations are only as accurate as that guess. The zones editor opens on the live drone, else the station nearest an existing ground zone, and its "Go to" menu jumps between stations; ground zones are tied to a video session, not to a station, so the list only labels which station each is near.
- The dashboard draws ground zones over the live video, projected from the drone's latest telemetry (once a second) with the same flat-ground model as the worker. The video lags telemetry by a fraction of a second, so outlines trail slightly while the drone moves and are steady on a hover. Zones on a hill or roof are off, and accuracy depends on the heading (see the station note above). The "Zones on video" checkbox hides it.
- Live video reaches the dashboard over HLS, which adds delay, so the picture lags the real scene and the alert. Measured on one Mac with the footage simulator (1080p) and MediaMTX run natively: the player sat about 0.6 s behind the live edge (steady for 15 s of playback). Encoding and the WebRTC hop were not timed separately, so expect roughly 1 s end to end locally; over a real radio link and the internet it will be higher and is not measured. After the simulator stopped, the stream was back about 4 s after it restarted; after MediaMTX restarted, about 4 s. With no stream the dashboard shows a status message, not a clip.
- Zone outlines are checked for crossing edges and a 1 m2 minimum, not for overlap with other zones. Overlapping zones each raise their own alert.
- When the model is slower than the stream, frames are skipped, so a very short breach can be missed.
- A person who is lost and found again gets a new track ID and can alert again. Tuning ByteTrack halved this on our clips, but it still happens, more when the worker is slow or the stream just reconnected.
- `captured_at` is when the frame reached the worker, not when the drone filmed it, so alert latency excludes the drone-to-worker delay.
- With `ZONES_FILE` (eval) the zones are fixed for the whole clip and not reloaded from the API.
- If the API is down for more than about a minute, detections from that time are logged but not delivered.

## Eval harness (#12)

- Recall is measured on 16 hand-labelled breach windows across 4 clips, so it is a small-sample estimate.
- In file mode `captured_at` is when the worker read the frame, so detection latency excludes the drone-to-worker delay and is not comparable to live streams.
- Display latency only covers incidents a supervisor actually opened (`first_seen_at` set) in the CUJ event; it is empty until a CUJ run happens.
- The eval event stores only the first zone segment as its API polygon (snapshot outline and pin). Detection uses the time-segmented `worker/zones/*.json` through `ZONES_FILE`, which is eval-only and file-only.
- Eval runs write real incidents and snapshots to the deployed database under `evt_eval_demo1`. The dashboard filters by `event_id` so they stay out of the supervisor feed, but nothing deletes them automatically.
- The eval needs `uv`, `ffprobe`, the gitignored clips in `data/footage/` and the deployed `CORE_API_URL`, `WORKER_API_KEY` and `DATABASE_URL`; it is not run in CI.

## Map from the drone's pose (#60)

- The ground is assumed flat, at the height of the takeoff point. On a slope, or with the drone launched from a roof or a hill, alerts land short of or past the real spot, by roughly the height difference times how far out the camera is looking.
- Altitude is DJI's height above takeoff, not above the ground under the drone. Take off from the field you're watching.
- Telemetry arrives about once a second and isn't matched to video frames. Positions are right while the drone hovers and loose while it flies or turns. A pose older than 3 s is dropped, and those alerts go without a ground position.
- The camera's field of view comes from config (`CAMERA_HFOV_DEG`, by drone model). The Mini 4 Pro's 64 degrees was measured on three of our straight-down hovers (Nov 6 and 28) by matching landmarks to the satellite map. DJI's spec works out to 69.7, which put points near the frame edge up to 8.5 m off. For a straight-down camera the field of view and the altitude can't be told apart, but two hovers at different heights gave the same 64.1. Other video modes or stabilisation settings may crop differently. A drone whose model isn't listed gets no ground positions.
- DJI reports gimbal yaw as a compass bearing, and the WildBridge simulator matches. If a real drone reports it relative to the nose, the map turns with the drone; the first hover will show it.
- No lens distortion model. Points near the frame corners can be off by a few percent of their distance.
- Only live streams use the pose. Replayed files keep the site map and its 4-point alignment. A clip replayed through MediaMTX looks like a live stream to the worker, so set `USE_DRONE_POSE=false` for it, or its alerts get the pose of whatever drone owns that session.
- The dashboard draws the camera's footprint for 16:9 video, which is what the Mini 4 Pro streams. The worker uses the real frame shape, so with other video shapes the outline and the pins disagree near the top and bottom edges.
- Breaches are placed at the bottom-centre of the person's box, crowds at the average of their feet. A person partly hidden at the frame edge is placed by the visible part.
- The dashboard map loads Esri World Imagery tiles from Esri's servers, so it needs internet access. Imagery can be a few years old.

## Drone adapter (`drone-adapter/`)

- Only run against the WildBridge simulator: no real drone has been flown by it, and WebRTC video from a real phone into MediaMTX is untested (only that MediaMTX accepts the WHIP settings).
- The adapter runs on a laptop on the same network as the phone running WildBridge. Running it on the phone itself, so a drone can work over cellular with no laptop, needs a WildBridge fork.
- WildBridge can't be told where to send video over its API. Its drone name and WHIP server are set by hand in the app; the adapter only checks them against the backend and warns.
- Safety limits are an altitude ceiling (120 m in the backend, configurable lower in the adapter), a radius from the home point (500 m by default) and an arrival timeout. There is no venue geofence polygon or no-fly area.
- Altitude is metres above the takeoff point, as DJI flies it, not above the ground under the drone or sea level. A station's height depends on where the drone took off.
- Tasks fly in a straight line to the target. There's no route planning around obstacles, and whether the drone's obstacle avoidance stays on while WildBridge flies it (virtual sticks) hasn't been checked on the Mini 4 Pro.
- Take-off, landing and return-to-home stay with the pilot; the adapter only flies an airborne drone to a pose.
- The dashboard can send a drone to a station. Creating stations and cancelling tasks are API calls only.
- One shared `DRONE_AGENT_KEY` for every adapter. Any adapter with it can report for any registered drone.
- WildBridge is unmaintained (its successor, Lyrebird, is BUSL-1.1, so not usable in production until 2028); we'd have to maintain a fork ourselves.
