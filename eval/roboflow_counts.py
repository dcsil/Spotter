"""Demo 3: the Demo 2 count test, run on a stock Roboflow Universe model (hosted inference).

Sends each labelled held-out frame as a JPEG and counts the `person` boxes Roboflow returns.
Raw counts are kept in eval/runs/roboflow/ so a re-run costs nothing.
Needs ROBOFLOW_API_KEY and ROBOFLOW_MODEL (project/version, e.g. coco/50) in the environment or the repo .env.
Usage (from ml-workers/): uv run --with inference-sdk python ../eval/roboflow_counts.py [--clip 00006]
"""

import argparse
import csv
import json
import os
import time
from collections import Counter
from pathlib import Path

from inference_sdk import InferenceHTTPClient

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "dronecrowd" / "VisDrone2020-CC"
RUNS = ROOT / "eval" / "runs" / "roboflow"


def load_env() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.lstrip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip('"'))


def people_per_frame(client: InferenceHTTPClient, model: str, clip: str, frames: list[int]) -> tuple[dict, float]:
    """Frame number -> people reported, and the seconds Roboflow took for the clip."""
    saved = RUNS / f"{clip}.json"
    if saved.exists():
        d = json.loads(saved.read_text())
        return {int(k): v for k, v in d["counts"].items()}, d["seconds"]
    started = time.monotonic()
    counts = {}
    for f in frames:
        result = client.infer(str(DATA / "sequences" / clip / f"{f:05d}.jpg"), model_id=model)
        counts[f] = sum(p["class"] == "person" for p in result["predictions"])
    seconds = time.monotonic() - started
    RUNS.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps({"counts": counts, "seconds": seconds}))
    return counts, seconds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", help="run one clip only (a dry run before spending credits on all 15)")
    a = ap.parse_args()

    load_env()
    model = os.environ["ROBOFLOW_MODEL"]
    client = InferenceHTTPClient(api_url="https://detect.roboflow.com", api_key=os.environ["ROBOFLOW_API_KEY"])
    clips = [r["clip"] for r in csv.DictReader((ROOT / "eval" / "dronecrowd-split.csv").open()) if r["split"] == "test"]
    if a.clip:
        clips = [a.clip]
    passed = total = 0
    seconds_total = 0.0
    for c in clips:
        truth = Counter(int(line.split(",")[0]) for line in (DATA / "annotations" / f"{c}.txt").read_text().split())
        counts, seconds = people_per_frame(client, model, c, sorted(truth))
        clip_pass = sum(abs(counts[f] - truth[f]) <= 0.2 * truth[f] for f in truth)
        passed += clip_pass
        total += len(truth)
        seconds_total += seconds
        first = min(truth)
        print(
            f"{c}: {clip_pass}/{len(truth)} frames within ±20% "
            f"(true ~{truth[first]}, Roboflow {counts[first]} on the first frame, {seconds:.0f} s)",
            flush=True,
        )
    print(f"Roboflow {model}: {passed}/{total} = {passed / total:.0%} of frames within ±20% ({seconds_total:.0f} s)")


if __name__ == "__main__":
    main()
