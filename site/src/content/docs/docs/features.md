---
title: Features
description: What each alpha feature does, and where it stops.
---

Spotter replaces watching a drone feed on one screen and keeping incident notes on another. The dashboard is one place to watch the video, review an alert and record the decision. Each feature below says what it does and what limits it. The full list is on [Limitations](/limitations/).

## Map-drawn zones

**What it does.** A supervisor draws a zone on the satellite map. It is an outline on the ground, so it stays put when the drone moves. The dashboard can draw the outline on the live video, and a checkbox hides it.

**Limits.**
- A zone is watched only where the camera sees the ground, and only while the drone's position is under about 3 seconds old.
- Zones seeded for the demo are fractions of the video frame. They drift when the drone moves.
- Zone edits and deletes reach the worker within about 2 seconds.

## Watch stations

**What it does.** A station is a named hover point. The zones panel can move the map to the live drone or to a station. Each zone in the list shows its nearest station.

**Limits.**
- A station's heading is only as good as the telemetry. Most simulator stations assume the camera faces north, so ground zones drawn from them are only as accurate as that guess.
- Stations and tasks are set through the API. The dashboard has no controls for creating them yet.

## Live video

**What it does.** The dashboard plays the drone's stream. The status reads **Live**, **Stalled** or **No live video**.

**Limits.**
- There is no recorded-clip fallback. With no stream, you see a status message.
- Video reaches the dashboard over HLS, which adds delay. On a local test it lagged by roughly 1 second end to end. Over a radio link it will be higher, and that is not measured.
- After the stream returns, give it a few seconds. A restart took about 4 seconds in the local test.

## Breach and crowding alerts

**What it does.** A breach alert fires when a person stays inside a closed zone. A crowding alert fires when a zone holds more people than its limit. Each alert shows the zone name, a confidence, a time and a snapshot, with a pin on the map. When the worker sent a close-up, See closeup under the snapshot opens it.

**Limits.**
- A person has to stay in the zone. A brief clip of the edge does not count.
- A crowding count is the latest detection for the whole zone, with no time window. A crowd you dismissed stays dismissed while the zone is over its limit, even if the crowd grows.
- When the model falls behind the stream it skips frames, so a very short breach can be missed.
- A person who is lost and found again can alert a second time.
- The default model finds no people in straight-down footage.

## Decisions

**What it does.** **Confirm** records a dispatch. **Dismiss** can include a reason of up to 500 characters. Either way the alert leaves the new list, and the decision is saved with the supervisor who made it.

**Limits.**
- Alerts stay on the dashboard. Nothing is sent by text, email or push.
- The list polls about every 1.5 seconds. It does not push.
- The login does not refresh. Sign in again when it expires.

## Several supervisors

**What it does.** Any email in the venue's supervisor list can sign in and decide alerts. Several people can work the same feed.

**Limits.**
- The first saved decision wins. If you open an alert someone else already handled, the screen says "Already decided by someone else." Take the next one.
- Supervisors are the emails configured for the venue. There are no other roles.

## Not in the beta

There is no packaged installer. Spotter runs from source with Docker Compose. The dashboard serves one event, chosen when that build is made.
