# Demo 3 results: competitive test

Every product gets the same two tests, one for each Spotter alert. Spotter's numbers here are measured before any Demo 3 improvement.

**Person and goal:** an event safety lead watching a drone feed wants to know (A) when one area has too many people in it and (B) when someone steps into an area that is closed.

## Test A: too many people in a zone

- **Clip:** `dronecrowd-00101.mp4`, 12 s at 25 fps, 1920x1080, straight down over a market street. No model of ours was trained on it (it is in `DRONECROWD_LOOKALIKES` in `tools/build_extra.py`).
- **Zone:** the middle of the frame, corners at 20% and 80% of the width and height. The labels put 99 to 109 people in it for the whole clip.
- **Capacity:** 49, half the labelled count on frame 1. The zone is over capacity from the first frame, so the clock starts when the clip starts.
- **Done when:** the product shows the zone is over capacity.
- **Measured:** seconds from clip start to that alert, and the zone count against the labels.
- **Count accuracy** uses the 450 held-out frames from Demo 2 (`score_counts.py`): share of frames with the count within ±20% of the labels.

## Test B: someone steps into a closed area

- **Clips:** five Okutama-Action clips at 1080p, 28 to 75 s each, 3 min 39 s in total. The drone looks down at an angle at 2 to 12 people on a field.
- **Zone:** the demo event's restricted area, the lower right of the frame (55% to 95% across, 35% to 95% down).
- **Truth:** the dataset labels every person on every frame, so we know when each person's feet are inside the zone. A stay of 1 s or more is an entry. There are 32 (`okutama_truth.py`).
- **Done when:** the product raises an alert on that person while they are in the zone, or up to 2 s after they leave.
- **Measured:** share of the 32 entries caught, alerts that match no entry, seconds from stepping in to the alert, and how often the people count for the whole frame is within one of the labels.

Both tests also record setup steps, whether it works on a live feed, and cost.

## Spotter baseline

MacBook (Apple M-series, `mps`). Each clip is played at real speed and the worker takes the newest frame each time, as it does on a live stream. Three runs of each test.

| Test A (`time_to_alert.py`, `topdown-s.pt`, 1920 px) | Result |
|---|---|
| Time to first crowding alert | 4.90 s, 4.37 s, 4.27 s (median 4.37 s). 3.0 s of that is the rule's hold time |
| Zone count at the alert | 51, 65, 65 against 107 labelled |
| Zone count within ±20% of the labels, this clip | 0 of 54, 65 and 66 processed frames. It counts about 60% of the people |
| Count accuracy, 450 held-out frames | 78% (Demo 2, detector only, no tracking) |
| Speed with tracking | 4.5, 5.4, 5.5 frames per second |

| Test B (`spotter_breach.py`, `yolo11n.pt`, 960 px) | Result |
|---|---|
| Entries caught | 25 of 32 (78%) in all three runs |
| Alerts that match no entry | 13 of 47, 15 of 50, 12 of 44 |
| Stepping in to the alert | median 0.27 s, 0.29 s, 0.29 s; worst 5.27 s to 5.68 s |
| People count within one of the labels | 31% to 32% of frames |
| Speed with tracking | 27 to 30 frames per second, the clip's own rate (one clip dipped to 19 in one run) |

| Both tests | Result |
|---|---|
| Live feed | Yes |
| Setup steps for a zone | No screen for it. Edit `config/demo-event.json` by hand (polygon as fractions, capacity for a crowd zone), seed the API again, start the worker |
| Cost | Our own laptop or one GPU machine; no per-minute fee |

### What the baseline shows

- Test A: the alert fired every time, 1.3 to 1.9 s after the fastest the rule allows. The count is low on this clip. On six frames across it the labels say 99 to 109 people in the zone, the detector finds 61 to 77 at the 0.25 threshold, and the worker's tracker reports 61 to 66.
- The 78% from Demo 2 is the detector on its own. The product counts tracked people, which is a little lower again. We have not yet scored the tracked count on the 450 held-out frames.
- Test B: it catches about 4 in 5 entries within a third of a second, but more than a quarter of its alerts match no entry, and it sees far fewer people than are in the frame.
- Setting up a zone needs a developer.

## Google Cloud Video Intelligence (person detection)

Run on 2026-11-16. Each clip is sent in the request and Google returns every person it tracked, with boxes over time (about 10 a second). It has no zones or alerts, so the zone rule is ours, applied to its boxes: for test A a sum of the boxes in the zone, for test B the worker's own rule (feet in the zone on 3 results in a row).

| Test A (`google_counts.py`) | Result |
|---|---|
| Time to an over-capacity result | None. It reported 0 people on the clip, so the zone never reads as over capacity |
| Count accuracy, 450 held-out frames | **0%** (0 of 450). No people reported on any of the 15 clips |
| Wait for results | 11 to 23 s for a 12 s held-out clip, 40 s for the 12 s test clip |

| Test B (`google_breach.py`) | Result |
|---|---|
| Entries caught | 25 of 32 (78%) |
| Alerts that match no entry | 8 of 37 |
| Stepping in to the alert, in clip time | median 0.27 s, worst 5.27 s |
| Wait for results | 35 to 61 s after sending a 28 to 75 s clip. Nothing is shown until the whole clip is done |
| People count within one of the labels | 24% of results |

| Both tests | Result |
|---|---|
| Live feed | Not for person detection. Its streaming mode covers labels, shots, explicit content and object tracking only |
| Setup steps for a zone | A cloud project, a billing account, the API switched on, and code to send the clip and apply a zone to the boxes. No screen for zones |
| Cost | Free for the first 1,000 minutes a month, then $0.10 a minute, each clip rounded up to a full minute. We used 23 minutes |

### What this shows

- From straight above, Google does not see people. The same code found people on every angled clip, so this is the model and not the test.
- On the angled view it catches the same 78% of entries as Spotter and raises fewer alerts that match nothing (8 of 37 against 12 to 15 of 44 to 50).
- It is not live. An entry 5 s into a 30 s clip is reported after the clip has ended and been processed, so the real wait is the rest of the clip plus 35 to 61 s.

## Spotter after the Demo 3 change

Run on 2026-11-18, same laptop, clips, zone, labels and matching as the baseline. Two changes to the breach alert ([#53](https://github.com/dcsil/Spotter/issues/53)):

- **A person must be in the zone for 0.4 s before the alert.** Before, 3 frames in a row (about 0.1 s) was enough. A frame or two where the tracker drops the person does not restart the 0.4 s.
- **Frames go to the model at 1280 px instead of 960 px.** Same model (`yolo11n.pt`).

| Test B (`spotter_breach.py`, 3 runs) | Baseline | After | Google |
|---|---|---|---|
| Entries caught | 25, 25, 25 of 32 | 26, 25, 26 of 32 | 25 of 32 |
| Alerts that match no entry | 13 of 47, 15 of 50, 12 of 44 (median 28%) | 8 of 45, 7 of 44, 8 of 43 (median 18%) | 8 of 37 (22%) |
| Stepping in to the alert, median | 0.27 s, 0.29 s, 0.29 s | 0.58 s, 0.63 s, 0.54 s | 0.27 s in clip time, shown 35 to 61 s after the clip is sent |
| Stepping in to the alert, worst | 5.27 s to 5.68 s | 5.62 s to 5.74 s | 5.27 s |
| People count within one of the labels | 31% to 32% of frames | 37% to 39% | 24% |
| Speed with tracking | 27 to 30 frames per second | 16 to 24 | Not live |

Test A is untouched by the change and was run again to check: the crowding alert fired in all 3 runs, at 4.96 s, 4.26 s and 5.62 s.

### Why these two changes

We logged every alert that matched no entry on one baseline run (12 of them). Most were real people whose feet crossed the edge of the zone for under a second, and 3 were low-confidence detections with no person there. A short hold removes the first kind.

To choose the settings we recorded the tracker's live output once per setup and replayed different rules on the same tracks:

| Setup (one recording each) | Entries caught | Alerts that match no entry | Median delay |
|---|---|---|---|
| 960 px, 3 frames (baseline rule) | 24 to 25 of 32 | 20% to 27% | 0.28 to 0.34 s |
| 960 px, 0.4 s hold | 23 to 24 of 32 | 16% to 18% | 0.59 to 0.69 s |
| 960 px, 0.7 s hold | 19 to 22 of 32 | 4% to 7% | 0.94 to 0.97 s |
| 1280 px, 0.4 s hold (chosen) | 26 of 32 | 16% | 0.62 s |
| Larger model (`yolo11s.pt`) at 960 px, 0.4 s hold | 26 of 32 | 24% | 0.69 s |

- The hold alone cuts the unmatched alerts but loses one or two real entries. A longer hold loses more.
- The larger picture wins those entries back. The larger model also does, but it raises more unmatched alerts and is slower.

### The same hold on Google's boxes

Google has no alert rule, so its 22% comes from our baseline rule applied to its boxes. With the 0.4 s hold applied to the same saved boxes it scores 7 of 37 (19%), still 25 of 32 caught, median 0.47 s in clip time. So with the same rule on both, Spotter (16% to 19%) and Google (19%) are level on unmatched alerts, and Spotter is the one that is live.

### What it cost

- Each alert comes about 0.3 s later.
- The breach worker processes 16 to 24 frames per second instead of every frame of a 30 frames per second clip.
- 6 or 7 of the 32 entries are still missed, the same as before.

## Roboflow (stock COCO model, `coco/50`)

Run on 2026-11-18. The model is the public COCO detector from Roboflow Universe, called through the hosted API with no training of ours, and only its `person` boxes count. It gives boxes for one image at a time and has no zones, tracking or alerts, so those are ours: for test A a count of the boxes, for test B about 10 frames a second go to Roboflow, ByteTrack joins the boxes into tracks, and the worker's own rule raises the alert (feet in the zone on 3 results in a row). The Okutama clips used here are our 848x480 copies.

| Test A (`roboflow_counts.py`) | Result |
|---|---|
| Time to an over-capacity result | None. It reported no people in the zone on all 60 frames sent (every 5th frame of the 12 s test clip, `roboflow_zone_workflow.py`), so the zone never reads as over capacity |
| Time to a zone count | 6.9 s from the first frame sent to the first count, most of it the first call. Each frame after that took about 0.25 s |
| Count accuracy, 450 held-out frames | **0%** (0 of 450). On the first frame of each clip it found 0 to 6 people where the labels have 35 to 417, and on the two frames we inspected it reported cars and a truck |
| Wait for results | About 0.1 s per image, 49 s for the 450 frames |

| Test B (`roboflow_breach.py`) | Result |
|---|---|
| Entries caught | 27 of 32 (84%) |
| Alerts that match no entry | 10 of 51 |
| Stepping in to the alert, in clip time | median 0.50 s, worst 1.00 s (results arrive about every 0.1 s and the rule needs 3) |
| Wait for results | 0.08 s median per image, 0.31 s worst. Nothing waits for the clip to end |
| People count within one of the labels | 46% of results |

| Both tests | Result |
|---|---|
| Live feed | Yes. Roboflow runs models on streams, billed by the hour |
| Setup steps for a zone | An account, the private API key, a model picked on Universe, then a Workflow of five blocks (detection, tracker, Time in Zone with the zone drawn as pixel points, a count, a capacity check) and code to send each frame with its video details. We built it through the API, not the Workflows screen, so no editor time is given |
| Cost | The free tier gives 10 credits a month. We sent about 2,730 images, the Workflow frames included; the cheapest listed rate is 0.000125 credits an image, about 0.3 credits for this run, and a large model costs more per image |

### What this shows

- From straight above, this model does not see people either. It labels some of the market as cars and trucks, so Test A fails for the same reason it fails on Google: the model, not the test.
- On the angled view it catches more entries than Spotter and Google (27 of 32 against 24 to 25) and its alerts are late by about half a second, but it raises fewer alerts that match nothing than Spotter (10 of 51 against 11 to 15 of 44 to 50).
- It works on a live feed and answers each image in under a second, which Google cannot do. Turning it into a zone alert still needs a developer.
