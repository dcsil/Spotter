---
title: API
description: The Spotter Core API, and a copy of its OpenAPI document.
---

The Core API is the only door to events, zones, incidents, and decisions. The dashboard, the detection worker, and the drone adapter all call it. The base URL is the one the venue is running. This docs site does not host the API.

The machine-readable spec is [openapi.json](/openapi.json).

## Supervisor

| Method | Path | What it does |
| --- | --- | --- |
| POST | `/v1/auth/login` | Exchange an email and password for an access token. |
| GET | `/v1/auth/me` | Who the token belongs to. |
| GET | `/v1/events/{event_id}` | The event the dashboard is showing. |
| GET, POST | `/v1/events/{event_id}/zones` | List zones, or add one. |
| GET, PATCH, DELETE | `/v1/events/{event_id}/zones/{zone_id}` | Read or change one zone. |
| GET | `/v1/incidents` | The alert list. |
| GET | `/v1/incidents/{incident_id}` | One alert. |
| GET | `/v1/incidents/{incident_id}/snapshot` | The snapshot image. |
| POST | `/v1/incidents/{incident_id}/seen` | Mark an alert as seen. |
| POST | `/v1/incidents/{incident_id}/dispatch` | Dispatch it. |
| POST | `/v1/incidents/{incident_id}/dismiss` | Dismiss it. |
| PUT, GET | `.../site-map` and `.../map-image` | The uploaded site photo and its alignment for a video session. |

## Worker and drone

These are not for the supervisor UI. The worker posts detections and reads the video session and the drone pose. The drone adapter registers a drone, sends heartbeats, and picks up fly-to tasks. Details and request bodies are in the OpenAPI file.
