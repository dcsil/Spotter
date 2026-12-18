---
title: Known limitations
description: What the Spotter beta doesn't do yet, where its results are less reliable, and what's next.
---

Spotter is in beta. This page lists what it doesn't do yet and where its results are less reliable, so you know what to expect before you set it up. The full technical list is [LIMITATIONS.md](https://github.com/dcsil/Spotter/blob/main/LIMITATIONS.md) in the code repository.

## Not in the beta

| Gap | What it means for you |
|---|---|
| No real drone has flown through Spotter yet | We tested with a simulator that replays flights we recorded with a DJI Mini 4 Pro. Live video from the WildBridge phone app into Spotter is untested. |
| No installer | You run Spotter from source with Docker Compose. The [setup guide](/setup/) walks through it. |
| Alerts only in the dashboard | Nothing is sent by text message, email or push notification, so someone has to watch the dashboard. |
| One event per dashboard | The dashboard shows the event it was built for. Past events and their alerts can't be browsed from it. |
| Updates every 1.5 seconds | The dashboard checks for new alerts every 1.5 s, so an alert can take up to that long to appear. |
| Some drone controls are API-only | The dashboard can send a drone to a station. Creating stations and cancelling a flight need the [API](/api/). Take-off and landing stay with the pilot. |
| One key for every drone | Every drone adapter shares one key, so any adapter with it can report for any drone. |
| No error tracking | If a component stops, nobody is told. Check the logs. |

## Where results are less reliable

- Alerts are placed on the map assuming flat ground at the drone's takeoff height. On slopes, stairs or roofs, pins land short of or past the real spot. On our test flights the median error was 2.84 m.
- The drone reports its position about once a second. Pins are accurate while it hovers and looser while it flies or turns.
- The default detection model finds no people in straight-down video. Straight-down crowds need our fine-tuned models, which the [setup guide](/setup/#step-5--model-weights) downloads.
- The default model is our night model, which finds the people in our recorded flights. It is weaker on dense crowds than our other fine-tune, `topdown-s.pt`, which in turn finds almost no one at night. A worker runs one model at a time.
- The close-up is cut from the frame the worker decoded, then scaled so its shorter side is at least 200 px. On the 1080p live path a person at 77 m is only a few pixels across, so the enlargement stays soft. A crowd shows the highest-confidence person. Alerts saved before this have no close-up.
- A person who leaves view and comes back can trigger a second alert.
- The satellite map loads from Esri's servers, so the dashboard needs internet access, and the imagery can be a few years old.

## Roadmap

These are next, in no fixed order:

- Fly a real drone through Spotter end to end.
- Push alerts to the dashboard instead of checking every 1.5 s.
- Give each drone its own key.
- Add error tracking, and an alarm when a component stops.

Spotter counts people and places them on a map. It will not add face recognition or track who people are.
