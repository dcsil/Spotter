"""Contract M2: share of held-out DroneCrowd frames where the people count is within ±20% of the label.

Usage (from ml-workers/): uv run python ../eval/score_counts.py MODEL [--imgsz 1920]
"""

import argparse
import csv
from collections import Counter
from pathlib import Path

from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "dronecrowd" / "VisDrone2020-CC"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--imgsz", type=int, default=1920)
    ap.add_argument("--conf", type=float, default=0.25)
    # Box-merge overlap; dense crowds lose real neighbours when it is low.
    ap.add_argument("--iou", type=float, default=0.7)
    ap.add_argument("--device", default="mps")
    # Pick settings on "val" (training scenes); report the contract number on "test" only.
    ap.add_argument("--split", default="test", choices=["test", "val"])
    a = ap.parse_args()

    model = YOLO(a.model)
    clips = [r["clip"] for r in csv.DictReader((ROOT / "eval" / "dronecrowd-split.csv").open()) if r["split"] == a.split]
    passed = total = 0
    for c in clips:
        truth = Counter(int(line.split(",")[0]) for line in (DATA / "annotations" / f"{c}.txt").read_text().split())
        frames = sorted(truth)
        clip_pass = 0
        for f in frames:
            r = model.predict(DATA / "sequences" / c / f"{f:05d}.jpg", classes=[0], imgsz=a.imgsz, conf=a.conf, iou=a.iou,
                              max_det=2000, device=a.device, verbose=False)[0]
            ok = abs(len(r.boxes) - truth[f]) <= 0.2 * truth[f]
            clip_pass += ok
        passed += clip_pass
        total += len(frames)
        print(f"{c}: {clip_pass}/{len(frames)} frames within ±20% (true ~{truth[frames[0]]}, counted {len(r.boxes)} on last frame)", flush=True)
    print(f"{a.split} {Path(a.model).name} imgsz={a.imgsz} conf={a.conf} iou={a.iou}: {passed}/{total} = {passed / total:.0%} of frames within ±20%")


if __name__ == "__main__":
    main()
