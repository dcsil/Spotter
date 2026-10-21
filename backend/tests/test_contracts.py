import json
from pathlib import Path

from app.incidents.ingest import DetectionEvent
from app.main import app

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"


def test_contracts_are_up_to_date():
    # Run `uv run python -m app.export_contracts` if this fails.
    assert json.loads((CONTRACTS / "openapi.json").read_text()) == app.openapi()
    assert json.loads((CONTRACTS / "detection-event.v1.schema.json").read_text()) == DetectionEvent.model_json_schema()
