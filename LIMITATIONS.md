# Known limitations

This file tracks deliberate simplifications and open gaps for Demo 1. See #15.

## Data tier / schema (#9)

- Zones are drawn as frame fractions (0..1), not ground coordinates. Demo 1 has no camera pose, so the spec's PostGIS ground polygons are deferred to a later phase.
- `config/demo-event.json` contains a placeholder restricted-zone polygon for the Okutama-Action clip. Real polygons come from the footage labelling in #6.
- `event.map_image_ref` is empty until the dashboard map asset is added in #11.
- No application `user` table yet; Supabase Auth owns user accounts and `decided_by` stores the verified Supabase user UUID.

## API (#10)

- One authorized supervisor email, set in `.env`; other Supabase users cannot access supervisor endpoints. Broader organization/event roles are not implemented.
- The backend login proxy returns a Supabase access token but does not implement refresh/logout endpoints. Sign in again when it expires, or use Supabase client session management.
- JWT verification uses Supabase asymmetric signing keys (ES256/RS256); legacy shared-secret signing is not supported. Already-issued tokens remain valid until expiry unless signing keys are revoked.
- Snapshot storage remains configured separately from the database; switching PostgreSQL to Supabase does not migrate JPEG objects.

## Dashboard (#11)

- The event map is a placeholder with a zone pin. It stays that way until `map_image_ref` points at a stored map and the API can serve it.
- The dashboard signs in via `POST /v1/auth/login` (Supabase-backed proxy); the UI stores the token in session storage and does not refresh it automatically.
- The alert feed polls every 1.5 s instead of pushing updates.

## Detection worker (#8)

- Pretrained COCO model (yolo11n): it finds no people in straight-down footage, so Demo 1 clips must be filmed at an angle. A drone-trained model (e.g. VisDrone) is a Demo 2 item.
- Ultralytics YOLO is AGPL-3.0. Fine for the course; a commercial build needs a licence or an Apache-2.0 model such as YOLOX.
- Zones are drawn on the video frame, so they drift when the drone moves. Fixing this needs camera pose or GPS.
- When the model is slower than the stream, frames are skipped, so a very short breach can be missed.
- A person who is lost and found again gets a new track ID and can alert again.
- `captured_at` is when the frame reached the worker, not when the drone filmed it, so alert latency excludes the drone-to-worker delay.
- Zones are loaded when the worker starts; editing a zone needs a worker restart.
- If the API is down for more than about a minute, detections from that time are logged but not delivered.
