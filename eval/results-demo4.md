# Demo 4 pivot contract: results

The contract is [`spotter/demo4/pivot-contract.md`](https://github.com/dcsil/Totally-Spies/blob/main/spotter/demo4/pivot-contract.md) in Totally-Spies. Trigger: Wednesday, December 2, 2026, 21:00 ET.

## Outcome

| | Threshold | Result | When measured |
|---|---|---|---|
| Metric 1: median map error | at most 5 m | **3.07 m** at 2 stations (11 landmarks), worst 5.26 m | Dec 1, before the trigger |
| Metric 2: walk-ins that raise a breach alert | at least 80% (16 of 20) | **4 of 4** at station #0010 only; #0001 not finished | Dec 2 to 3, **after** the trigger |
| "Today" number: old 4-point alignment from station 1, checked at station 2 | none | Not run | — |

**By our own rule, the contract counts as failed.** It says "a test we cannot run by the trigger date counts as failed", and metric 2 was not run by 21:00 on December 2. We did not fly the planned field test with cones and a person walking in 20 times. Both metrics were measured instead on drone footage we had already recorded, which is not the test the contract describes. The differences are listed under Method.

Measured that way, metric 1 is within its threshold: zones and alerts placed from the drone's pose land within about 3 m of the real spot. Metric 2 caught every person who walked into the zone at #0010, but that is 4 people at one station, not 20 walk-ins at two. The same zone does land on the same ground from #0001, a station with a different height, position and heading (picture below), but its walk-ins were not counted in time.

**Our call:** keep the pose-based map, and fly the contract's cone test (2 stations, 20 walk-ins) as the first task of beta. We are not switching to a fallback yet: map error passed on real flights and the zone held its ground from a second station. The walk-in count is the part we still owe.

## The footage

Four straight-down hovers by Muaawiz's DJI Mini 4 Pro over a lit Walmart parking lot in Mississauga at night, with the DJI `.SRT` telemetry (GPS and height above takeoff for every frame). The `.SRT` has no heading or camera angles: the camera is straight down (no perspective on cars or lines), and each clip's heading was fitted from landmarks. On a real flight the heading comes from telemetry, so this run does not test heading telemetry.

| Clip | Date | Height | Heading | Used for |
|---|---|---|---|---|
| #0010 | Nov 28 | 77 m | 307° | metric 1, metric 2 |
| #0009 | Nov 28 | 77 m | 308° | metric 1 (50 m from #0010) |
| #0001 | Nov 6 | 69.5 m | 219° | metric 2 (20 m from #0010) |

![Both stations' frames draped onto the satellite map from their pose alone](demo4/map-two-stations.jpg)

## Metric 1: map error

The contract used cones on field-line corners. These clips have none, so we used permanent landmarks that also show on the Esri satellite map: planter-island ends and cart-corral ends and corners. Each landmark was found in the video frame and on the satellite map, and the frame point was placed on the map with the worker's own projection (`ml-workers/worker/camera.py`), using the `.SRT` GPS exactly as recorded.

Only the heading and the field of view were fitted. The GPS was never adjusted, so GPS error and the satellite map's own offset both count. Each landmark is scored with a fit that did not include it, and each clip uses the field of view measured on the other clips.

| Station | Landmarks | Errors (m) | Median |
|---|---|---|---|
| #0010 | 6 | 3.07, 2.95, 5.26, 1.59, 2.84, 3.26 | 3.01 |
| #0009 | 5 | 1.51, 1.29, 3.63, 3.77, 4.07 | 3.63 |
| **Both** | **11** | 10 of 11 under 5 m | **3.07** |

The one over 5 m (5.26 m) is a planter-island end that was hard to pick out on the satellite image, flagged as uncertain before fitting. With #0001 added (6 more landmarks, a different day and heading), the median over 17 landmarks is 2.84 m and 16 are under 5 m.

The same work measured the Mini 4 Pro's field of view at 64°, against 69.7° from DJI's spec ([Spotter #66](https://github.com/dcsil/Spotter/pull/66)). With 69.7°, the median at the two stations is 3.25 m, but points near the frame edge are up to 8.5 m off.

## Metric 2: walk-ins caught

One 18 m square was drawn once on the satellite map, aligned with the parking rows, where both #0010 and #0001 can see it (#0010 and #0009 share too little ground). It was never moved. It covers the accessible-parking block next to a planter island, where shoppers walk to and from their cars.

![The same square projected into both stations' frames](demo4/zone-drawn-once.jpg)

**System.** Each clip was run through the live worker's own code and settings: `PersonTracker` with the night model `topdown-overnight.pt` at 1920 px, every 3rd frame, and `BreachRule` with the ground zone and the station's pose. Every breach alert has its clip time and ground position.

**Truth.** Every frame was run with the same detector to find every track whose feet were inside the square. Each was checked by eye on zoomed 4K crops (people, carts, false hits), and tracks of the same person were merged. A shopper and the cart they push become one person. An entry is a person inside the square for at least 1 s, as in Demo 3. The square was also checked once a second by eye for anyone the detector missed.

**Caught.** An entry is caught if a breach alert fires while the person is inside, or up to 2 s after, within 3 m of where they stand. Each alert counts for one person only.

| Station | People who entered | Caught | Extra alerts on the same people | Alerts on no one |
|---|---|---|---|---|
| #0010 | 4 | **4** | 2 (on the carts they pushed) | 1 (a car roof) |
| #0001 | Not finished: the alert pass was still running at submission | | | |


## Method differences from the contract

- Recorded hovers, not a live flight on the trigger date. Shoppers, not a planned walker. Landmarks, not cones.
- Metric 2 uses #0010 and #0001, two different evenings, because they are the only pair whose views share a usable area.
- The heading comes from landmarks, not telemetry.
- Truth for metric 2 starts from the same detector, checked by eye. It measures tracking and the alert rule, not people the detector never sees at all.
- The old 4-point alignment comparison was not run.

## What is still not tested

- Heading and gimbal angles from a real drone's telemetry.
- A drone flying between stations rather than hovering at them.
- A live field test with cones and planned walk-ins.

## Reproduce

The clips are in the team Drive folder; they aren't committed because they show members of the public. The station poses are in the metric 2 section above. The landmark picks, per-landmark errors and the metric 2 scripts are kept with the clips. The metric 2 script imports the worker's own `PersonTracker`, `BreachRule` and `Zone` and runs them with each station's `Pose`, so it measures the code on `main`.
