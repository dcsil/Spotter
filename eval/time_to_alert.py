"""Demo 3 baseline: how long Spotter takes to raise a crowding alert on a clip played at its real speed.

The clip is fed the way a live stream is: the worker always gets the newest frame and skips the rest.
Usage (from ml-workers/):
  PYTHONPATH=. uv run --with scipy python ../eval/time_to_alert.py ../data/dronecrowd/topdown-s.pt
"""

import argparse
import time
from pathlib import Path

import cv2
import scipy.io

from worker.breach import Zone, point_in_polygon
from worker.crowd import CrowdRule
from worker.detector import PersonTracker

ROOT = Path(__file__).resolve().parents[1]
TRUTH = ROOT / "data" / "dronecrowd" / "full" / "test_data" / "ground_truth"
# Same zone as the demo event's crowd area.
ZONE = Zone("zone", [(0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8)])


def labelled_in_zone(seq: str, frame: int, width: int, height: int) -> int:
    heads = scipy.io.loadmat(TRUTH / f"GT_img{seq}{frame:03d}.mat")["image_info"][0, 0]["location"][0, 0]
    return sum(point_in_polygon((x / width, y / height), ZONE.polygon) for x, y in heads[:, :2].tolist())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    # 00101 was never trained on (see DRONECROWD_LOOKALIKES in tools/build_extra.py).
    ap.add_argument("--clip", default=str(ROOT / "data" / "footage" / "dronecrowd-00101.mp4"))
    ap.add_argument("--seq", default="101")
    ap.add_argument("--imgsz", type=int, default=1920)
    ap.add_argument("--device", default="mps")
    ap.add_argument("--capacity", type=int, help="default: half the labelled count in the zone on frame 1")
    a = ap.parse_args()

    cap = cv2.VideoCapture(a.clip)
    fps, total = cap.get(cv2.CAP_PROP_FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    capacity = a.capacity or labelled_in_zone(a.seq, 1, w, h) // 2
    rule = CrowdRule({ZONE.id: capacity})

    tracker = PersonTracker(a.device, a.model, a.imgsz)
    ok, first = cap.read()
    tracker.model.predict(first, imgsz=a.imgsz, device=a.device, verbose=False)  # load and warm up before timing
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    alert, processed, close, index = None, 0, 0, -1
    start = time.monotonic()
    while True:
        newest = int((time.monotonic() - start) * fps)
        if newest >= total:
            break
        while index < newest:
            cap.grab()
            index += 1
        ok, image = cap.retrieve()
        if not ok:
            break
        tracks = tracker.track(image)
        now = time.monotonic() - start
        counted = sum(point_in_polygon(t.feet(w, h), ZONE.polygon) for t in tracks)
        truth = labelled_in_zone(a.seq, index + 1, w, h)
        processed += 1
        close += abs(counted - truth) <= 0.2 * truth
        if rule.update([ZONE], tracks, w, h, now) and alert is None:
            alert = (now, counted, truth)

    print(f"{Path(a.clip).name}, {Path(a.model).name}, imgsz={a.imgsz}, capacity={capacity}")
    print(f"processed {processed}/{total} frames = {processed / (total / fps):.1f} fps")
    print(f"zone count within ±20% of the label on {close}/{processed} processed frames")
    if alert:
        print(f"first alert {alert[0]:.2f} s after the clip started (counted {alert[1]}, labelled {alert[2]})")
    else:
        print("no alert")


if __name__ == "__main__":
    main()
