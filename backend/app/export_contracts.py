import json
from pathlib import Path

from app.incidents.ingest import DetectionEvent, DetectionEventV1_1, DetectionEventV1_2
from app.main import app

contracts = Path(__file__).resolve().parents[2] / "contracts"
for name, schema in (
    ("openapi.json", app.openapi()),
    ("detection-event.v1.schema.json", DetectionEvent.model_json_schema()),
    ("detection-event.v1.1.schema.json", DetectionEventV1_1.model_json_schema()),
    ("detection-event.v1.2.schema.json", DetectionEventV1_2.model_json_schema()),
):
    (contracts / name).write_text(json.dumps(schema, indent=2) + "\n")
    print(f"wrote contracts/{name}")
