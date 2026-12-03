# backend

Core API (FastAPI): the data tier (#9) and the HTTP API (#10).

Only the backend touches the database and the snapshot bucket. The worker and dashboard go through the API.

## Run it

Needs Docker and [uv](https://docs.astral.sh/uv/). From the repo root:

```sh
cp .env.example .env              # if you haven't already
docker compose up -d db storage
cd backend
uv sync
uv run alembic upgrade head       # create or update the tables
uv run python -m app.seed         # load config/demo-event.json and create the snapshot bucket
```

The migration and seed are repeatable, but seeding intentionally updates configuration to match `config/demo-event.json`; it is not a substitute for copying existing database rows.

For Supabase, set `DATABASE_URL` to the transaction-pooler URI and `DIRECT_URL` to the session-pooler URI for migrations. Use connection details from the project's Connect dialog and URL-encode the password. Alembic uses `DIRECT_URL` when set; explicit test URLs take precedence. The application disables psycopg prepared statements for transaction-pooler compatibility and requires TLS for Supabase hosts. Prisma's `pgbouncer=true` option is removed before reaching psycopg.

Docker Compose now honors `DATABASE_URL` from `.env` instead of forcing the local database. The local `db` service remains available for development/tests; its address inside Compose is `db:5432`, while host tools use the published port. If using only local PostgreSQL, leave `DIRECT_URL` unset. Never set `TEST_DATABASE_URL` to the Supabase application database: the optional migration test drops application tables.

A PostgreSQL migration enables row-level security on all six application tables with no browser-facing policies. The trusted SQL backend connection can access them; anonymous/authenticated Data API clients cannot. Supabase Auth's own schema is not modified. Snapshot storage remains separate and local unless its S3 settings are changed.

## API

`docker compose up -d` runs migrations, seeds and serves the API on http://localhost:8000. Try it at http://localhost:8000/docs. Running outside Docker: `uv run uvicorn app.main:app --reload`.

| Who | Auth | Routes |
|---|---|---|
| Supervisor (dashboard) | `Authorization: Bearer <token>` from `POST /v1/auth/login` | `GET /v1/auth/me`, `GET /v1/events/{id}`, `GET /v1/incidents?status=new`, `GET /v1/incidents/{id}`, `GET /v1/incidents/{id}/snapshot`, `POST /v1/incidents/{id}/seen`, `POST /v1/incidents/{id}/dispatch`, `POST /v1/incidents/{id}/dismiss` |
| Worker | `X-Worker-Key` header | `GET /v1/worker/video-sessions/{id}`, `POST /v1/detections` |

Missing or invalid login is 401; a wrong worker key is 403. `POST /v1/auth/login` exchanges the submitted email/password with Supabase Auth and returns its access token, not a locally minted token. The API verifies ES256/RS256 signatures against the project's JWKS, including issuer, audience, expiry, user UUID, and authenticated role. `SUPERVISOR_EMAIL` restricts access to one approved supervisor; a valid token for another user returns 403. `decided_by` records the verified Supabase user UUID.

Set `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_JWKS_URL` (optional; otherwise derived from the project URL), `SUPERVISOR_EMAIL`, and a strong `WORKER_API_KEY` in the ignored `.env`. Create the supervisor account in Supabase Auth first; the backend does not register accounts. No Supabase secret/service-role key or shared JWT secret is needed. Token lifetime follows Supabase project settings; sign in again after expiry or let a Supabase client manage session refresh. Keep test-account passwords out of source control.

`POST /v1/detections` is multipart: a `detection` field with JSON matching `contracts/detection-event.v1.schema.json` or `contracts/detection-event.v1.1.schema.json` (picked by `schema_version`), and an optional `snapshot` JPEG (5 MB max). Sending the same `detection_id` again returns its incident with `duplicate: true`. A decision is final: a second dispatch or dismiss is 409.

Folding (201 `new_incident: true` for a new incident, 200 when folded):
- `zone_breach`: same track in the same zone within 60 s. The incident keeps the most confident snapshot.
- `crowding`: same zone within 60 s (a crowd has no track). The worker re-sends every 30 s while the zone stays over capacity, so one ongoing crowd is one incident. The incident shows the latest `people_count` and the snapshot that goes with it.
- For both, `people_count` and `map_point` follow the most recently *captured* detection, so a late retry can't roll them back. A detection without a `map_point` keeps the last known one.

Contract v1.1 adds to 1.0 without changing it, so 1.0 workers keep working:
- `type`: `zone_breach` or `crowding`
- `track_id`: required for `zone_breach`, absent for `crowding`
- `people_count`: required for `crowding`
- `map_point`: optional `[x, y]` on the video session's site map, fractions 0..1. It can be absent or `null` (the worker sends `null` when the session has no alignment).

A worker sends breaches as 1.1 only when it has a `map_point`. The API accepts 1.0 and 1.1 breaches and folds them together.

The contracts are `contracts/openapi.json`, `contracts/detection-event.v1.schema.json` and `contracts/detection-event.v1.1.schema.json`. Regenerate them after changing a route: `uv run python -m app.export_contracts`.

**Site maps.** Each video session has its own site map, because each drone covers its own area:
- A supervisor uploads the session's site map: `PUT /v1/events/{event}/video-sessions/{session}/site-map` with a JPEG reference frame, the monitored-area `boundary` and optionally `meta` and `alignment` (4 landmark pairs). It replaces the previous map, alignment included. The image is stored in the snapshot bucket and served by `GET .../map-image` (bearer token).
- `GET /v1/events/{id}` returns `video_sessions[].map`:
  - `{boundary}` once a map is uploaded; the dashboard fetches the image from `map-image`
  - otherwise `{image}`, a static fallback from the seed config, such as `/maps/field.svg` in `frontend/public/maps/`
  - `null` when neither exists
- `GET /v1/worker/video-sessions/{id}` returns the zones with their `capacity` and `map: {frame_points, map_points}` (or `null`). The worker builds a projection from the 4 landmark pairs and sends each alert's `map_point`.
- Incidents return `video_session_id`, so the dashboard knows which map a `map_point` is on.
- Zone editing is a browser call, so the dashboard's origin must be in `CORS_ORIGINS` (terraform variable `cors_origins` in `infra/environments/ca-central-1`; the default is the local Vite server, `http://localhost:5173`). `DELETE` is allowed there. The desktop app must serve the built dashboard (`frontend/dist`) from a local static server at exactly `http://localhost:4173` (not `file://`, which sends `Origin: null`), so every site sends the same origin; it is listed in `cors_origins`. Its calls are made by the dashboard in the browser window, not from the app's main process. A change to `terraform.tfvars` redeploys the API through the CD pipeline, which restarts the tasks; the zone routes need that redeploy to exist.
- Supervisors manage ground zones with `POST /v1/events/{event_id}/zones`, `PUT` and `DELETE /v1/events/{event_id}/zones/{zone_id}` (supervisor token). Outlines have 3 to 100 corners, must not cross themselves and must cover at least 1 m2; a bad one is a 422 that says why. The worker polls `GET /v1/worker/video-sessions/{id}` about every 2 s, which now carries `geo_polygon` and `revision`.
- A zone with a `capacity` is counted for crowding. The worker then skips breach alerts in that zone.

## Layout

Modules follow the Core Backend modules in the TSADS spec (section 4). They are code boundaries in one app, not separate services.

| Path | What it owns |
|---|---|
| `app/auth/` | Supervisor login and the worker key |
| `app/events/` | Event Manager: `event`, `eventzone` |
| `app/fleet/` | Fleet Manager: `drone`, `videosession` |
| `app/incidents/` | Incident Manager: `incident`, `detection` |
| `app/db.py` | Engine, `get_session` dependency, shared column types (UTC timestamps, JSON, enums) |
| `app/storage.py` | Private S3-compatible snapshot bucket |
| `app/seed.py`, `app/seed_config.py` | Seed script and the schema it validates `config/*.json` against |
| `migrations/` | Alembic migrations |

## Schema

```
event 1──* videosession *──1 drone
  │            │
  1            1
  *            *
eventzone ─────┘
  1
  *
incident 1──* detection
```

All timestamps are `timestamptz` in UTC. A naive datetime is rejected on write.

**event**: one monitored event.
`id`, `name`, `map_image_ref` (object key of the map the dashboard pins zones on), `created_at`, `updated_at`

**drone**: `id`, `name`, `model`, `created_at`, `updated_at`

**videosession**: one camera stream on the Media Gateway.
`id` (what the worker passes as `VIDEO_SESSION_ID`), `event_id`, `drone_id`, `stream_path` (unique; `drone1` means `rtsp://<gateway>:8554/drone1`), `map_image_ref`, `site_boundary`, `site_map_meta`, `map_alignment`, `map_image`, `created_at`, `updated_at`

- `map_image_ref`, `site_boundary` and `site_map_meta` describe the uploaded site map: the object key of the reference frame, the monitored-area outline (fractions of the image) and where the frame came from.
- `map_alignment` is `{frame_points, map_points}`: 4 landmarks in the video frame and the same 4 on the map, as fractions. It is the only copy the worker reads. An upload sets it (or clears it). The seed fills it from the config only while no map is uploaded, so restarts never overwrite an upload.
- `map_image` is the static fallback shown before an upload, e.g. `/maps/field.svg`.

**eventzone**: a named area watched by one video session.
`id`, `event_id`, `video_session_id`, `name`, `type` (`restricted` / `monitor` / `landing`), `polygon`, `pin_x`, `pin_y`, `capacity`, `revision`, `created_at`, `updated_at`

- `capacity` (optional, at least 0) means the zone is counted for crowding: an alert fires once more people than this stay inside.

- `polygon` is `[[x, y], ...]` as fractions of frame width and height, with `[0, 0]` at the top-left. That way it works at any resolution. The seed requires at least 3 points, all inside the frame, and a non-zero area.
- `pin_x`, `pin_y` are the zone's position on the event map image, also fractions.
- `revision` goes up whenever the seed changes a zone, and each incident records the revision that fired it.
- `geo_polygon` (optional): the outline on the ground, as `{latitude, longitude}` corners. A zone needs this or a frame `polygon`. With a drone pose the worker tests people against this outline. JSON column, not PostGIS.
- `deleted_at`: set when a supervisor removes the zone. The row stays because incidents and detections point at it; the zone is hidden from the event and the worker. Late detections for it are still accepted.
- `revision` also goes up when a supervisor changes the outline, type or capacity (not the name). The worker reloads zones when an `(id, revision)` pair changes.

**incident**: what the supervisor sees and decides on.
`id` (UUID), `zone_id`, `zone_revision`, `type` (`zone_breach` / `crowding`), `confidence` (highest so far), `track_id` (breaches only), `people_count` (crowding, latest), `map_x`, `map_y` (latest site-map position; the API returns them as `map_point`), `first_captured_at`, `last_captured_at`, `created_at`, `first_seen_at`, `status` (`new` / `dispatched` / `dismissed`), `decided_by`, `decided_at`, `dismiss_reason`, `evidence_ref`, `detection_count`

- Detections that fold (see the API section) join one incident, whatever its status, so a dismissed person or crowd doesn't re-alert. `last_captured_at` and `detection_count` grow as they do.
- The database enforces the shape of each type: a breach has a `track_id`; a crowd has a `people_count` and no `track_id`. `map_x`/`map_y` are both set or both empty, and fractions. `detection` has the same checks.
- Display latency for the eval (#12) is `first_seen_at - first_captured_at`.
- The database enforces that a decision is complete: `decided_by` and `decided_at` are set exactly when `status` is not `new`. `dismiss_reason` is only allowed on dismissed incidents.
- Indexes: `(status, created_at)` for the alert feed, `(zone_id, track_id, last_captured_at)` for the fold-in lookup.

**detection**: every raw detection a worker sends, kept for dedupe, audit and eval.
`detection_id` (primary key, so the same detection twice is a no-op), `incident_id`, `schema_version`, `event_id`, `drone_id`, `video_session_id`, `zone_id`, `type`, `confidence`, `track_id`, `people_count`, `map_x`, `map_y`, `model_version`, `captured_at`, `inferred_at`, `received_at`, `media_time_s`, `evidence_ref`, `payload` (the full JSON as received)

Enum columns are `VARCHAR` with a `CHECK` constraint instead of native Postgres enums, so adding a value is a one-line migration.

## Snapshot storage

Snapshots go in a private S3-compatible bucket: SeaweedFS from `docker compose` locally, Supabase Storage (S3 API) or S3 when deployed. Keys look like `snapshots/<event_id>/<video_session_id>/<detection_id>.jpg`. Key parts are checked, so an ID from a worker can't escape the prefix. Clients never get bucket URLs; the API serves snapshots (`GET /v1/incidents/{id}/snapshot`, #10).

Settings (from `.env`):

| Variable | Local default |
|---|---|
| `DATABASE_URL` | `postgresql://spotter:spotter@localhost:5432/spotter` (a `postgres://` URL from Supabase works as is) |
| `S3_ENDPOINT_URL` | `http://localhost:8333` (leave empty for AWS S3) |
| `S3_REGION` | `us-east-1` |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | any value for local SeaweedFS |
| `S3_BUCKET` | `spotter-snapshots` |

## Seed data

`config/demo-event.json` holds the demo event, drones, video sessions and zones. The seed checks the whole file (unique IDs, references, polygon shape) before it touches the database, then upserts everything in one transaction. It never deletes, since incidents may point at old zones.

```sh
uv run python -m app.seed --config ../config/other-event.json   # another file
uv run python -m app.seed --skip-storage                         # database only
```

The zone in `demo-event.json` is a starting point. The real polygons come from the footage labelling in #6.

`demo-event.json` seeds two drones, each with a site map and alignment, and a crowd zone with a `capacity`:

```json
"map": {
  "image": "/maps/field.svg",
  "frame_points": [[x, y], [x, y], [x, y], [x, y]],
  "map_points":   [[x, y], [x, y], [x, y], [x, y]]
}
```

`map` is optional and describes the static fallback. A map without the two point sets shows pins only. The seed checks the landmarks (no 3 on one line, since no projection can be built from that). Its landmarks are placeholders; an uploaded site map replaces both the image and the alignment. See `LIMITATIONS.md`.

## Changing the schema

1. Edit the models in `app/<module>/models.py`.
2. `uv run alembic revision --autogenerate -m "what changed"`, then read the generated file in `migrations/versions/`.
3. `uv run alembic upgrade head`.

Never edit a migration that is already on `main`. Add a new one.

## Tests and lint

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

Tests use in-memory SQLite and a mocked S3, so they need no services. To also check that models and migrations match on Postgres, point `TEST_DATABASE_URL` at a throwaway database. The test drops every table in it.

```sh
docker compose exec db psql -U spotter -c "create database spotter_test"
TEST_DATABASE_URL=postgresql://spotter:spotter@localhost:5432/spotter_test uv run pytest
```
