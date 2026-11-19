"""Demo 3: the breach test on a stock Roboflow Universe model (hosted inference).

Roboflow returns boxes per image and has no zones or alerts, so the rest is ours, the same as the worker's:
about 10 frames a second go to Roboflow, ByteTrack joins the `person` boxes into tracks, and the worker's
BreachRule (feet inside the zone on 3 results in a row, one alert per person per 30 s) raises the alerts.
Raw boxes are kept in eval/runs/roboflow/ so a re-run costs nothing.
Needs ROBOFLOW_API_KEY and ROBOFLOW_MODEL in the environment or the repo .env.
Usage (from ml-workers/):
  PYTHONPATH=.:../eval uv run --with inference-sdk --with supervision python ../eval/roboflow_breach.py
"""

import json
import os
import time

import cv2
import numpy as np
import supervision as sv
from inference_sdk import InferenceHTTPClient
from okutama_truth import CLIPS, ROOT, ZONE, Alert, Truth, clip_path, count_close, report, score
from roboflow_counts import load_env

from worker.breach import BreachRule, Track, Zone

RUNS = ROOT / "eval" / "runs" / "roboflow"
# Every 3rd frame of a 30 fps clip, about 10 results a second.
STEP = 3


def boxes_per_result(client: InferenceHTTPClient, model: str, clip: str) -> dict:
    """Clip seconds -> person boxes [x1, y1, x2, y2, confidence] in pixels, plus size, fps and the wait."""
    saved = RUNS / f"okutama-{clip}.json"
    if saved.exists():
        return json.loads(saved.read_text())
    cap = cv2.VideoCapture(str(clip_path(clip)))
    fps = cap.get(cv2.CAP_PROP_FPS)
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    results, waits, index = [], [], 0
    started = time.monotonic()
    while True:
        ok, image = cap.read()
        if not ok:
            break
        if index % STEP == 0:
            sent = time.monotonic()
            predictions = client.infer(image, model_id=model)["predictions"]
            waits.append(time.monotonic() - sent)
            people = [
                [
                    p["x"] - p["width"] / 2,
                    p["y"] - p["height"] / 2,
                    p["x"] + p["width"] / 2,
                    p["y"] + p["height"] / 2,
                    p["confidence"],
                ]
                for p in predictions
                if p["class"] == "person"
            ]
            results.append([index / fps, people])
        index += 1
    data = {"w": w, "h": h, "fps": fps, "results": results, "seconds": time.monotonic() - started, "per_call_s": waits}
    RUNS.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps(data))
    return data


def main():
    load_env()
    model = os.environ["ROBOFLOW_MODEL"]
    client = InferenceHTTPClient(api_url="https://detect.roboflow.com", api_key=os.environ["ROBOFLOW_API_KEY"])
    rows, close, results_total, calls, waits = {}, 0, 0, 0, []
    for clip in CLIPS:
        truth = Truth(clip)
        data = boxes_per_result(client, model, clip)
        rule = BreachRule([Zone("zone", [list(p) for p in ZONE])])
        tracker = sv.ByteTrack(frame_rate=round(data["fps"] / STEP))
        alerts = []
        for t, people in data["results"]:
            if people:
                arr = np.array(people)
                found = sv.Detections(xyxy=arr[:, :4], confidence=arr[:, 4], class_id=np.zeros(len(arr), dtype=int))
            else:
                found = sv.Detections.empty()
            tracked = tracker.update_with_detections(found)
            tracks = [
                Track(int(i), tuple(float(v) for v in box), float(c))
                for i, box, c in zip(tracked.tracker_id, tracked.xyxy, tracked.confidence, strict=True)
            ]
            alerts += [
                Alert(t, b.track.feet(data["w"], data["h"])) for b in rule.update(tracks, data["w"], data["h"], t)
            ]
            close += count_close(truth, t, len(people))
        results_total += len(data["results"])
        calls += len(data["per_call_s"])
        waits += data["per_call_s"]
        rows[clip] = score(truth, alerts)
    report(f"Roboflow {model}", rows, (close, results_total))
    waits.sort()
    print(f"{calls} results sent; one answer takes {waits[len(waits) // 2]:.2f} s (median), {waits[-1]:.2f} s (worst)")


if __name__ == "__main__":
    main()
