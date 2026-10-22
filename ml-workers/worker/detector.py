from pathlib import Path

import numpy as np
from ultralytics import YOLO

from worker.breach import Track

MODEL = "yolo11n.pt"
MODEL_VERSION = "yolo11n-coco-bytetrack"
IMGSZ = 960
# Low on purpose: ByteTrack needs weak detections to keep tracks alive.
MIN_CONFIDENCE = 0.1
PERSON = 0
TRACKER = str(Path(__file__).with_name("bytetrack.yaml"))


class PersonTracker:
    def __init__(self, device: str) -> None:
        self.model = YOLO(MODEL)
        self.device = device

    def track(self, image: np.ndarray) -> list[Track]:
        boxes = self.model.track(
            image,
            persist=True,
            classes=[PERSON],
            conf=MIN_CONFIDENCE,
            imgsz=IMGSZ,
            tracker=TRACKER,
            device=self.device,
            verbose=False,
        )[0].boxes
        if boxes is None or boxes.id is None:
            return []
        return [
            Track(int(tid), tuple(float(v) for v in xyxy), float(conf))
            for tid, xyxy, conf in zip(boxes.id.tolist(), boxes.xyxy.tolist(), boxes.conf.tolist(), strict=True)
        ]
