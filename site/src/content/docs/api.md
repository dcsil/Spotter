---
title: API
description: The Spotter Core API, its keys and endpoints, and how to deploy it.
---

The dashboard, the ML worker and the drone adapter all talk to one service, the Core API, each with its own key. This page lists what each one can call and how to deploy the API. The machine-readable spec is [openapi.json](/openapi.json).

- Production: `https://api.totallynotspying.ca`
- Local: `http://localhost:8000`
- Interactive reference, where you can try each call: `https://api.totallynotspying.ca/docs`

## Keys

| Caller | Header | Where the value comes from |
|---|---|---|
| Supervisor dashboard | `Authorization: Bearer <token>` | `POST /v1/auth/login` with a Supabase email and password. The email must be in the API's `SUPERVISOR_EMAIL`. |
| ML worker | `X-Worker-Key: <key>` | The API's `WORKER_API_KEY` |
| Drone adapter | `X-Agent-Key: <key>` | The API's `DRONE_AGENT_KEY` |

A missing key returns 401 and a wrong one returns 403. Each key only opens its own caller's endpoints.

## Sign in

```sh
curl -X POST https://api.totallynotspying.ca/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email": "you@example.com", "password": "..."}'
# {"access_token": "eyJ...", "token_type": "bearer"}

curl https://api.totallynotspying.ca/v1/auth/me -H 'Authorization: Bearer eyJ...'
```

Tokens don't refresh. Sign in again when one expires.

## Supervisor endpoints

All need the bearer token.

| Call | What it does |
|---|---|
| `GET /v1/auth/me` | The signed-in supervisor. |
| `GET /v1/events/{event_id}` | The event with its zones and video sessions. |
| `POST /v1/events/{event_id}/zones` | Draws a zone: `name`, `type` (`restricted`, `monitor` or `landing`), `geo_polygon` (3 to 100 corners on the ground, edges not crossing), `video_session_id`, and an optional `capacity`. A zone with a capacity raises crowding alerts; one without raises breach alerts. |
| `PUT /v1/events/{event_id}/zones/{zone_id}` | Changes a zone. The worker picks up the change within about 2 seconds. |
| `DELETE /v1/events/{event_id}/zones/{zone_id}` | Stops watching a zone. Its past alerts are kept. |
| `GET /v1/incidents` | Lists alerts. Filter with `event_id`, `status` (`new`, `dispatched` or `dismissed`) and `limit`. |
| `GET /v1/incidents/{incident_id}` | One alert, with its latest people count and map position. |
| `GET /v1/incidents/{incident_id}/snapshot` | The alert's snapshot, as a JPEG. |
| `GET /v1/incidents/{incident_id}/crop` | The close-up of the person, as a JPEG. |
| `POST /v1/incidents/{incident_id}/seen` | Records that a supervisor opened the alert. |
| `POST /v1/incidents/{incident_id}/dispatch` | Confirms the alert (the dashboard's Confirm button). |
| `POST /v1/incidents/{incident_id}/dismiss` | Dismisses it, with an optional `reason` of up to 500 characters. |
| `GET /v1/drones` | The registered drones and their latest telemetry. |
| `GET /v1/events/{event_id}/stations` | Lists stations: named positions a drone can fly to. |
| `PUT /v1/events/{event_id}/stations/{station_id}` | Creates or changes a station: latitude, longitude, altitude, heading and camera angle. |
| `POST /v1/drones/{drone_id}/tasks` | Sends a drone to a station (`station_id`) or a position (`pose`). |
| `GET /v1/drones/{drone_id}/tasks` | The drone's tasks and their status. |
| `POST /v1/drones/{drone_id}/tasks/{task_id}/cancel` | Cancels a task. |
| `PUT /v1/events/{event_id}/video-sessions/{video_session_id}/site-map` | Uploads a fixed site map for a replayed clip. Live drone video uses the satellite map instead. |
| `GET /v1/events/{event_id}/video-sessions/{video_session_id}/map-image` | That site map's image. |

A decision on an alert someone already decided returns 409.

## ML worker endpoints

All need `X-Worker-Key`.

| Call | What it does |
|---|---|
| `GET /v1/worker/video-sessions/{video_session_id}` | The worker's assignment: the event and the zones to watch. |
| `GET /v1/worker/video-sessions/{video_session_id}/pose` | The drone's latest position, how old it is (`age_s`) and its camera's field of view. |
| `POST /v1/detections` | Reports an alert. See below. |

`POST /v1/detections` takes a multipart form with these fields:

- `detection`: the detection as JSON, using the detection event schema (versions 1.0, 1.1 or 1.2; 1.2 adds the alert's latitude and longitude).
- `snapshot` (optional): a JPEG of the frame, up to 5 MB.
- `crop` (optional): a JPEG close-up of the person from that same frame, up to 5 MB.

It returns 201 when the detection opens a new incident, and 200 when it joins an existing one or the same `detection_id` was already received. Workers resend with the same `detection_id`, so a retry never creates a second alert. Breach alerts for the same person in the same zone within 60 seconds join one incident; crowding alerts join by zone. A detection that names an unknown event, drone, video session or zone returns 422, and a snapshot over 5 MB returns 413.

## Drone adapter endpoints

All need `X-Agent-Key`.

| Call | What it does |
|---|---|
| `PUT /v1/agent/drones/{drone_id}` | Registers the drone: `name`, `adapter` and an optional `model`. |
| `POST /v1/agent/drones/{drone_id}/heartbeat` | Sends the drone's telemetry. The adapter sends it once a second. |
| `PUT /v1/agent/drones/{drone_id}/tasks/{task_id}/status` | Reports a task's progress: `accepted`, `arrived`, `failed`, `rejected` or `cancelled`, with an optional `detail`. |

`GET /health` needs no key and returns 200 when the API is up.

## Status codes

| Code | Meaning |
|---|---|
| 401 | Missing or expired key or token. |
| 403 | Wrong key, or the email isn't a supervisor. |
| 409 | The alert was already decided, the task can't move to that status, or the station ID belongs to another event. |
| 413 | Snapshot over 5 MB, or site map image over 10 MB. |
| 422 | The body doesn't match the schema, or it names something that doesn't exist. |
| 429 | Too many sign-in attempts. |
| 503 | Sign-in isn't configured, or the API can't reach Supabase. |

## Run it locally

You need Docker.

```sh
cp .env.example .env        # then fill in the change-me values
docker compose up -d
```

| Service | Address |
|---|---|
| Core API | `http://localhost:8000` |
| Dashboard | `http://localhost:5173` |
| MediaMTX | RTSP `:8554` for the worker, HLS `:8888` for the dashboard, WHIP `:8889` for drones |
| Database | Postgres on `:5432` |
| Snapshot storage | `:8333` |

The ML worker and the drone adapter run outside Docker. The [setup guide](/setup/) covers them.

## Deploy to AWS

The API runs on AWS in `ca-central-1` (ECS Fargate behind a load balancer) and keeps snapshots in S3. The database and sign-in run on Supabase.

### One-time setup

1. Create the Terraform state bucket with `infra/bootstrap`.
2. Run `terraform apply` once in `infra/environments/ca-central-1` with your own AWS credentials. It creates the role GitHub Actions deploys with and prints its ARN as `github_actions_role_arn`.
3. In the GitHub repository, add the secrets `DATABASE_URL`, `DIRECT_URL`, `SUPABASE_PUBLISHABLE_KEY`, `WORKER_API_KEY`, `DRONE_AGENT_KEY` and `AWS_ROLE_ARN`, and the variables `SUPABASE_URL`, `SUPABASE_JWKS_URL` and `SUPERVISOR_EMAIL`.
4. Point the API's domain at the load balancer with a CNAME record. The first deploy prints the load balancer's address if the domain doesn't resolve yet.

### Each release

Tag a commit on `main` and push the tag:

```sh
git tag v1.0.0 && git push origin v1.0.0
```

The tag starts the deploy workflow:

1. CI runs every component's tests.
2. Terraform updates the infrastructure.
3. The API image is built and pushed to ECR.
4. ECS switches to the new image. If the new version fails its health check, ECS rolls back to the previous one.
5. A smoke test checks that `/health` answers and that `/v1/auth/me` returns 401 without a token.

### Shutting it down

`infra/environments/ca-central-1/destroy-paid.sh` removes what costs money while idle (the load balancer, the ECS service, the image registry, logs and secrets) and keeps the free parts. `destroy.sh` removes everything, so only run it when the team agrees.
