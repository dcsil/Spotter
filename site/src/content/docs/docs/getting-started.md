---
title: Getting started
description: What Spotter is, who it is for, and the shortest path to your first alert.
---

Spotter watches drone video for people standing in closed zones and for zones that hold too many people. When it finds one, it saves an alert with a snapshot and a pin on the map. A supervisor reads the alert on the dashboard and confirms or dismisses it.

It is for the supervisor of a venue or event, someone who has to decide whether to send help. In the beta you run Spotter yourself and create your own supervisor account during [Setup](/setup/#step-2--sign-in-supabase), in a free Supabase project.

## The shortest path to a first alert

1. Finish [Setup](/setup/). It takes about 30 minutes plus downloads and ends with the dashboard open and a simulated drone flying real footage.
2. Follow the [Tutorial](/tutorial/). It draws a zone, sends the drone and waits for the first breach.
3. Sign in to the dashboard with your supervisor email and password.
4. Wait for an alert. The **Alerts** button pulses red when one arrives. Open it to see the list. The list refreshes about every 1.5 seconds. The dashboard serves one event, so there is no menu of past events.
5. Select the alert. Read the zone name, the confidence and the time, and look at the snapshot.
6. Check the map pin. It is right while the camera is near the view used to place it. Otherwise the pin falls back to the zone's own marker.
7. Choose **Confirm** or **Dismiss**. A dismiss can include a short reason. When the decision is saved, the alert leaves the new list.

The [Workflow](/how-it-works/workflow/) page draws this path and the three things that can go wrong on it.

## Good to know

- If the screen says someone else already decided the alert, take the next one.
- If the feed says it is unavailable, wait. The list needs the API to be up.
- The login does not refresh itself. Sign in again when the session expires.
- Alerts appear on the dashboard only. Nothing goes out by text, email or push.

Next, see [Features](/docs/features/) for what each part does and where it stops.
