"""Demo 3 baseline: Spotter's breach alert on the Okutama clips, each played at its real speed.

Usage (from ml-workers/): PYTHONPATH=.:../eval uv run python ../eval/spotter_breach.py
"""

import argparse
import time

import cv2
from okutama_truth import CLIPS, ZONE, Alert, Truth, clip_path, count_close, report, score

from worker.breach import BreachRule, Zone
from worker.detector import PersonTracker


def run(clip: str, model: str, imgsz: int, device: str):
    truth = Truth(clip)
    cap = cv2.VideoCapture(str(clip_path(clip)))
    fps, total = cap.get(cv2.CAP_PROP_FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    tracker = PersonTracker(device, model, imgsz)  # a fresh tracker per clip
    rule = BreachRule([Zone("zone", [list(p) for p in ZONE])])
    _, first = cap.read()
    tracker.model.predict(first, imgsz=imgsz, device=device, verbose=False)  # load and warm up before timing
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    alerts, close, processed, index = [], 0, 0, -1
    start = time.monotonic()
    while (newest := int((time.monotonic() - start) * fps)) < total:
        if newest == index:  # faster than the clip: wait for the next frame
            time.sleep(0.002)
            continue
        while index < newest:
            cap.grab()
            index += 1
        ok, image = cap.retrieve()
        if not ok:
            break
        tracks = tracker.track(image)
        now = time.monotonic() - start
        processed += 1
        close += count_close(truth, index / fps, len(tracks))
        alerts += [Alert(now, b.track.feet(w, h), index / fps) for b in rule.update(tracks, w, h, now)]
    return score(truth, alerts), close, processed, processed / (total / fps)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="yolo11n.pt")
    ap.add_argument("--imgsz", type=int, default=1280)
    ap.add_argument("--device", default="mps")
    a = ap.parse_args()
    rows, close, processed, speeds = {}, 0, 0, []
    for clip in CLIPS:
        rows[clip], c, n, speed = run(clip, a.model, a.imgsz, a.device)
        close, processed = close + c, processed + n
        speeds.append(speed)
    report(f"Spotter ({a.model}, {a.imgsz} px)", rows, (close, processed))
    print(f"speed with tracking, played live: {min(speeds):.1f} to {max(speeds):.1f} frames per second")


if __name__ == "__main__":
    main()
