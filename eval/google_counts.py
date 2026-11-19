"""Demo 3: the Demo 2 count test, run on Google Cloud Video Intelligence person detection.

Sends each held-out clip (30 labelled frames at 2.5 fps) and counts the people Google reports on each frame.
Raw responses are kept in eval/runs/google/ so a re-run costs nothing.
Usage (from ml-workers/): uv run --with google-cloud-videointelligence python ../eval/google_counts.py
"""

import csv
import json
import time
from collections import Counter
from pathlib import Path

from google.cloud import videointelligence_v1 as vi

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "dronecrowd"
RUNS = ROOT / "eval" / "runs" / "google"
CLIP_FPS = 2.5


def people_per_frame(clip: str) -> tuple[Counter, float]:
    """Frame number (from 1) -> people reported, and the seconds Google took."""
    saved = RUNS / f"{clip}.json"
    if saved.exists():
        d = json.loads(saved.read_text())
        return Counter({int(k): v for k, v in d["counts"].items()}), d["seconds"]
    started = time.monotonic()
    result = (
        vi.VideoIntelligenceServiceClient()
        .annotate_video(
            request={
                "features": [vi.Feature.PERSON_DETECTION],
                "input_content": (DATA / "videos" / f"dronecrowd-{clip}.mp4").read_bytes(),
                "video_context": {"person_detection_config": {"include_bounding_boxes": True}},
            }
        )
        .result(timeout=900)
    )
    seconds = time.monotonic() - started
    counts = Counter()
    for annotation in result.annotation_results[0].person_detection_annotations:
        for track in annotation.tracks:
            for seen in track.timestamped_objects:
                counts[round(seen.time_offset.total_seconds() * CLIP_FPS) + 1] += 1
    RUNS.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps({"counts": counts, "seconds": seconds}))
    return counts, seconds


def main():
    clips = [r["clip"] for r in csv.DictReader((ROOT / "eval" / "dronecrowd-split.csv").open()) if r["split"] == "test"]
    passed = total = 0
    for c in clips:
        truth = Counter(
            int(line.split(",")[0])
            for line in (DATA / "VisDrone2020-CC" / "annotations" / f"{c}.txt").read_text().split()
        )
        counts, seconds = people_per_frame(c)
        clip_pass = sum(abs(counts[f] - truth[f]) <= 0.2 * truth[f] for f in truth)
        passed += clip_pass
        total += len(truth)
        first = min(truth)
        print(
            f"{c}: {clip_pass}/{len(truth)} frames within ±20% "
            f"(true ~{truth[first]}, Google {counts[first]} on the first frame, {seconds:.0f} s)",
            flush=True,
        )
    print(f"Google person detection: {passed}/{total} = {passed / total:.0%} of frames within ±20%")


if __name__ == "__main__":
    main()
