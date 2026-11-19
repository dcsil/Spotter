"""Demo 3 test A, Roboflow side: a zone-count Workflow built through the API and run on the test clip.

The Workflow is detection (stock COCO, person only) -> ByteTrack -> Time in Zone (the zone) -> count -> over capacity.
Frames go to Roboflow's hosted Workflows endpoint one at a time with video metadata, the way a stream would.
Needs ROBOFLOW_API_KEY and ROBOFLOW_MODEL in the environment or the repo .env.
Usage (from ml-workers/): uv run python ../eval/roboflow_zone_workflow.py [--every 5]
"""

import argparse
import base64
import os
import time

import cv2
import httpx
from roboflow_counts import ROOT, load_env

CLIP = ROOT / "data" / "footage" / "dronecrowd-00101.mp4"
# The middle of the frame at 20% to 80%, the same zone as the Spotter baseline, in pixels of the 848x480 clip.
ZONE_FRACTIONS = [(0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8)]
CAPACITY = 49


def specification(model: str, zone: list[list[int]]) -> dict:
    return {
        "version": "1.0",
        "inputs": [{"type": "WorkflowImage", "name": "image"}],
        "steps": [
            {
                "type": "roboflow_core/roboflow_object_detection_model@v2",
                "name": "people",
                "images": "$inputs.image",
                "model_id": model,
                "class_filter": ["person"],
            },
            {
                "type": "roboflow_core/byte_tracker@v3",
                "name": "tracker",
                "image": "$inputs.image",
                "detections": "$steps.people.predictions",
            },
            {
                "type": "roboflow_core/time_in_zone@v3",
                "name": "zone",
                "image": "$inputs.image",
                "detections": "$steps.tracker.tracked_detections",
                "zone": zone,
                "triggering_anchor": "BOTTOM_CENTER",
            },
            {
                "type": "roboflow_core/property_definition@v1",
                "name": "count",
                "data": "$steps.zone.timed_detections",
                "operations": [{"type": "SequenceLength"}],
            },
            {
                "type": "roboflow_core/expression@v1",
                "name": "over",
                "data": {"count": "$steps.count.output"},
                "switch": {
                    "type": "CasesDefinition",
                    "cases": [
                        {
                            "type": "CaseDefinition",
                            "condition": {
                                "type": "StatementGroup",
                                "statements": [
                                    {
                                        "type": "BinaryStatement",
                                        "left_operand": {"type": "DynamicOperand", "operand_name": "count"},
                                        "comparator": {"type": "(Number) >"},
                                        "right_operand": {"type": "StaticOperand", "value": CAPACITY},
                                    }
                                ],
                            },
                            "result": {"type": "StaticCaseResult", "value": True},
                        }
                    ],
                    "default": {"type": "StaticCaseResult", "value": False},
                },
            },
        ],
        "outputs": [
            {"type": "JsonField", "name": "count", "selector": "$steps.count.output"},
            {"type": "JsonField", "name": "over_capacity", "selector": "$steps.over.output"},
        ],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--every", type=int, default=5, help="send every Nth frame of the 25 fps clip")
    a = ap.parse_args()

    load_env()
    cap = cv2.VideoCapture(str(CLIP))
    fps = cap.get(cv2.CAP_PROP_FPS)
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    zone = [[round(x * w), round(y * h)] for x, y in ZONE_FRACTIONS]
    spec = specification(os.environ["ROBOFLOW_MODEL"], zone)
    print(f"{CLIP.name}: {w}x{h}, {fps:.0f} fps, zone {zone}, capacity {CAPACITY}")

    started = time.monotonic()
    first_count = first_over = None
    sent = index = 0
    while True:
        ok, image = cap.read()
        if not ok:
            break
        if index % a.every == 0:
            payload = {
                "api_key": os.environ["ROBOFLOW_API_KEY"],
                "specification": spec,
                "inputs": {
                    "image": {
                        "type": "base64",
                        "value": base64.b64encode(cv2.imencode(".jpg", image)[1]).decode(),
                        "video_metadata": {
                            "video_identifier": "dronecrowd-00101",
                            "frame_number": index,
                            "frame_timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                            "fps": fps,
                            "comes_from_video_file": True,
                        },
                    }
                },
            }
            reply = httpx.post("https://detect.roboflow.com/infer/workflows", json=payload, timeout=120)
            reply.raise_for_status()
            out = reply.json()["outputs"][0]
            sent += 1
            now = time.monotonic() - started
            if first_count is None:
                first_count = now
            if out["over_capacity"] and first_over is None:
                first_over = now
            print(
                f"frame {index} (clip {index / fps:.1f} s): {out['count']} in the zone, "
                f"over capacity {out['over_capacity']}"
            )
        index += 1
    print(f"{sent} frames sent in {time.monotonic() - started:.1f} s")
    print(f"first zone count after {first_count:.2f} s")
    print("over capacity: " + (f"first after {first_over:.2f} s" if first_over is not None else "never"))


if __name__ == "__main__":
    main()
