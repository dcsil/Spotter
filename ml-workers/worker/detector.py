from pathlib import Path

import numpy as np
from ultralytics import YOLO

from worker.breach import Track

# Low on purpose: ByteTrack needs weak detections to keep tracks alive.
MIN_CONFIDENCE = 0.1
PERSON = 0
# Dense crowds have hundreds of people; YOLO's default cap is 300.
MAX_PEOPLE = 2000


def model_version(model_path: str) -> str:
    return f"{Path(model_path).stem}-bytetrack"
TRACKER = str(Path(__file__).with_name("bytetrack.yaml"))


class PersonTracker:
    def __init__(self, device: str, model_path: str = "yolo11n.pt", imgsz: int = 960) -> None:
        self.model = YOLO(model_path)
        self.device = device
        self.imgsz = imgsz

    def track(self, image: np.ndarray) -> list[Track]:
        boxes = self.model.track(
            image,
            persist=True,
            classes=[PERSON],
            conf=MIN_CONFIDENCE,
            imgsz=self.imgsz,
            max_det=MAX_PEOPLE,
            tracker="bytetrack.yaml",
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
