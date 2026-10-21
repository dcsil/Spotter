import json
from pathlib import Path

from app.incidents.ingest import DetectionEvent
from app.main import app

contracts = Path(__file__).resolve().parents[2] / "contracts"
for name, schema in (
    ("openapi.json", app.openapi()),
    ("detection-event.v1.schema.json", DetectionEvent.model_json_schema()),
):
    (contracts / name).write_text(json.dumps(schema, indent=2) + "\n")
    print(f"wrote contracts/{name}")
