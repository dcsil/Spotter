"""Demo 3: the breach test on Google Cloud Video Intelligence person detection.

Google returns each person as a track of boxes over time and has no zones, so the zone rule here is ours,
the same as the worker's: feet inside the zone on 3 results in a row, one alert per person per 30 s.
Raw results are kept in eval/runs/google/ so a re-run costs nothing.
Usage (from ml-workers/):
  PYTHONPATH=.:../eval uv run --with google-cloud-videointelligence python ../eval/google_breach.py
"""

import json
import time
from collections import Counter

from google.cloud import videointelligence_v1 as vi
from okutama_truth import CLIPS, ROOT, ZONE, Alert, Truth, clip_path, count_close, feet, report, score

from worker.breach import point_in_polygon

RUNS = ROOT / "eval" / "runs" / "google"


def tracks(clip: str) -> tuple[list[list], float]:
    """Each track as [[seconds, x1, y1, x2, y2], ...] in frame fractions, and the seconds Google took."""
    saved = RUNS / f"okutama-{clip}.json"
    if saved.exists():
        d = json.loads(saved.read_text())
        return d["tracks"], d["seconds"]
    started = time.monotonic()
    result = (
        vi.VideoIntelligenceServiceClient()
        .annotate_video(
            request={
                "features": [vi.Feature.PERSON_DETECTION],
                "input_content": clip_path(clip).read_bytes(),
                "video_context": {"person_detection_config": {"include_bounding_boxes": True}},
            }
        )
        .result(timeout=900)
    )
    seconds = time.monotonic() - started
    found = []
    for annotation in result.annotation_results[0].person_detection_annotations:
        for track in annotation.tracks:
            found.append(
                [
                    [o.time_offset.total_seconds(), b.left, b.top, b.right, b.bottom]
                    for o in track.timestamped_objects
                    for b in [o.normalized_bounding_box]
                ]
            )
    RUNS.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps({"tracks": found, "seconds": seconds}))
    return found, seconds


def main():
    rows, close, frames, waits = {}, 0, 0, []
    for clip in CLIPS:
        truth = Truth(clip)
        found, seconds = tracks(clip)
        waits.append(seconds)
        alerts, per_time = [], Counter()
        for track in found:
            streak, last = 0, None
            for t, *box in sorted(track):
                per_time[t] += 1
                streak = streak + 1 if point_in_polygon(feet(box), ZONE) else 0
                if streak >= 3 and (last is None or t - last >= 30):
                    last = t
                    alerts.append(Alert(t, feet(box)))
        rows[clip] = score(truth, alerts)
        close += sum(count_close(truth, t, n) for t, n in per_time.items())
        frames += len(per_time)
    report("Google person detection", rows, (close, frames))
    print(f"wait for results: {min(waits):.0f} to {max(waits):.0f} s per clip. Delays above are clip time, not waiting")


if __name__ == "__main__":
    main()
