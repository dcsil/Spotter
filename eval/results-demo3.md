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
