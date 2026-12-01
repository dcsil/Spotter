"""Load the demo event, drones, video sessions, zones and stations from config/*.json. Safe to run any number of times.

Usage (from backend/):  uv run python -m app.seed [--config ../config/demo-event.json] [--skip-storage]
"""

import argparse
import logging
from collections import Counter
from pathlib import Path
from typing import Any

from sqlmodel import Session, SQLModel

from app.db import get_engine
from app.models import Drone, Event, EventZone, VideoSession, WatchStation
from app.seed_config import SeedConfig
from app.storage import SnapshotStore

log = logging.getLogger("spotter.seed")

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "demo-event.json"


def load_config(path: Path) -> SeedConfig:
    return SeedConfig.model_validate_json(path.read_text())


def _upsert(
    session: Session, model: type[SQLModel], id_: str, values: dict[str, Any], *, bump_revision: bool = False
) -> str:
    row = session.get(model, id_)
    if row is None:
        session.add(model(id=id_, **values))
        return "created"
    changed = {k: v for k, v in values.items() if getattr(row, k) != v}
    if not changed:
        return "unchanged"
    for k, v in changed.items():
        setattr(row, k, v)
    if bump_revision:
        row.revision += 1
    session.add(row)
    return "updated"


def seed(session: Session, config: SeedConfig) -> Counter[str]:
    """Upsert everything in one transaction. Rows missing from the config are kept: incidents may reference them."""
    stats: Counter[str] = Counter()
    ev = config.event

    stats[f"event {_upsert(session, Event, ev.id, {'name': ev.name, 'map_image_ref': ev.map_image_ref})}"] += 1
    for d in config.drones:
        stats[f"drone {_upsert(session, Drone, d.id, {'name': d.name, 'model': d.model})}"] += 1
    # Flush parents before children so foreign keys resolve inside the transaction.
    session.flush()
    for v in config.video_sessions:
        m = v.map
        values = {
            "event_id": ev.id,
            "drone_id": v.drone_id,
            "stream_path": v.stream_path,
            "map_image": m and m.image,
        }
        # The config's landmarks fit its static image. An uploaded site map brings its own alignment (or none),
        # and the seed runs on every API start, so it must never overwrite an upload.
        existing = session.get(VideoSession, v.id)
        if existing is None or existing.map_image_ref is None:
            values["map_alignment"] = (
                {"frame_points": [[x, y] for x, y in m.frame_points], "map_points": [[x, y] for x, y in m.map_points]}
                if m and m.frame_points
                else None
            )
        stats[f"video session {_upsert(session, VideoSession, v.id, values)}"] += 1
    session.flush()
    for z in config.zones:
        values = {
            "event_id": ev.id,
            "video_session_id": z.video_session_id,
            "name": z.name,
            "type": z.type,
            "polygon": [[x, y] for x, y in z.polygon],
            "pin_x": z.pin.x,
            "pin_y": z.pin.y,
            "capacity": z.capacity,
        }
        stats[f"zone {_upsert(session, EventZone, z.id, values, bump_revision=True)}"] += 1
    for st in config.stations:
        values = {"event_id": ev.id, **st.model_dump(exclude={"id"})}
        stats[f"station {_upsert(session, WatchStation, st.id, values)}"] += 1

    session.commit()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="seed file (default: %(default)s)")
    parser.add_argument("--skip-storage", action="store_true", help="don't create the snapshot bucket")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    config = load_config(args.config)
    with Session(get_engine()) as session:
        stats = seed(session, config)
    log.info(
        "seeded %s from %s: %s", config.event.id, args.config, ", ".join(f"{k}={n}" for k, n in sorted(stats.items()))
    )

    if not args.skip_storage:
        store = SnapshotStore.from_settings()
        log.info("bucket %s %s", store.bucket, "created" if store.ensure_bucket() else "already exists")


if __name__ == "__main__":
    main()
