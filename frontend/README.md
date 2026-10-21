# frontend

Supervisor dashboard (React + TypeScript, Vite). See #11.

All incident data goes through the Core API with a bearer token. A supervisor signs in, sees new alerts (polled every 1.5 s) with their snapshot and zone pin, and dispatches or dismisses them without leaving the page.

## Run it (development)

From this directory:

```sh
cp .env.example .env
npm install
npm run dev
```

Open http://localhost:5173. The dev server uses port **5173** so it matches `CORS_ORIGINS` in the repo root `.env.example`.

Set `VITE_API_URL` to the API origin (default `http://localhost:8000`). Vite inlines it at build time. `VITE_EVENT_ID` (default `evt_demo1`) picks the event whose zones the map pins come from.

If sign-in shows **Not Found**, another app may be bound to port 8000 (check `curl -s http://localhost:8000/openapi.json` — Spotter’s title is **Spotter Core API**). Start Spotter with `BACKEND_PORT=8001 docker compose up -d backend` and set `VITE_API_URL=http://localhost:8001` in `frontend/.env`, then restart `npm run dev`.

## Try the alert flow

1. Start the API (`docker compose up -d backend`) and the dashboard.
2. Sign in with `SUPERVISOR_EMAIL` and `SUPERVISOR_PASSWORD` from the root `.env`.
3. Create an alert with `POST /v1/detections` (see `backend/README.md`; it needs the `X-Worker-Key` header). It shows up within about 2 seconds.
4. Select it, then Dispatch or Dismiss (the reason is optional). It leaves the feed.

## Event map

The map is a placeholder with a pin at the zone's `pin_x` / `pin_y`. To show a real map once it is stored and served by the API, return `{ mode: "image", url }` from `src/hooks/useEventMapUrl.ts`; `EventMapPlaceholder` already renders it and keeps the pin.

## Run it (Docker)

From the repo root, with `.env` configured:

```sh
docker compose up -d backend
docker compose up -d --build frontend
```

The dashboard is at http://localhost:5173. The image bakes `VITE_API_URL=http://localhost:8000` so the browser can reach the published API port on your machine.

## Build

```sh
npm run build
npm run preview   # optional: serve dist locally
```
