---
title: Features
description: What a supervisor can do in the beta.
---

Spotter replaces watching a drone feed on one screen and keeping incident notes on another. The beta dashboard is one place to review an alert and record the decision.

## Alerts

- A **restricted zone** alert fires when a person stays inside a closed area. A brief clip of the edge is not enough.
- A **crowding** alert fires when a zone holds more people than its limit. The count is the latest detection, and it stays in force while the zone is over capacity.
- Each alert shows the zone name, a confidence, a time, and a snapshot.
- **Dispatch** or **Dismiss** is saved. The alert then leaves the new list. A dismiss can include a reason of up to 500 characters.

## Map

- Alert dots sit on a satellite map.
- A supervisor can upload a site photo and draw the monitored border for a video session.
- Ground zones drawn on that map are the ones that follow the ground when the drone moves. They are only watched where the camera can see the ground.
- The dashboard can draw those zone outlines on the live video. A checkbox hides them.

## Video

- The dashboard plays the live stream. It does not fall back to a recorded clip when the stream stops. While the stream is buffering it shows **Stalled** instead of **Live**.
- Live video over HLS lags the scene. On a local test that lag was on the order of a second, and it will be higher over a radio link. See [Limitations](/limitations/).

## What is not a feature yet

Alerts stay on the dashboard. There is no text, email, or push. There is no packaged installer. The full list is on [Limitations](/limitations/).
