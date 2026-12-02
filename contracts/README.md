# contracts

API and event contracts shared by every component. See #8, #10 and #35.

- `openapi.json`: the Core API.
- `detection-event.v1.schema.json`: zone breach, schema_version 1.0.
- `openapi.json` also describes supervisor zone editing (`/v1/events/{event_id}/zones`); ground coordinates are `{latitude, longitude}` objects everywhere, never `[lon, lat]`.
- `detection-event.v1.1.schema.json`: adds `crowding`, `people_count` and `map_point`, schema_version 1.1. It only adds to 1.0, so 1.0 workers keep working.
- `detection-event.v1.2.schema.json`: adds `geo_point` (`{"latitude", "longitude"}`), where the alert is on the ground, worked out from the drone's pose. schema_version 1.2, only adding to 1.1. Workers read the pose from `GET /v1/worker/video-sessions/{id}/pose`.

All four are generated: `cd backend && uv run python -m app.export_contracts`.
