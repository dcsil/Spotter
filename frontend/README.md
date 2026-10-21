# frontend

Supervisor dashboard (React + TypeScript, Vite). See #11.

All incident data goes through the Core API with a bearer token. This folder is the skeleton; alert feed, login and decisions come next.

## Run it (development)

From this directory:

```sh
cp .env.example .env
npm install
npm run dev
```

Open http://localhost:5173. The dev server uses port **5173** so it matches `CORS_ORIGINS` in the repo root `.env.example`.

Set `VITE_API_URL` to the API origin (default `http://localhost:8000`). Vite inlines it at build time.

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
