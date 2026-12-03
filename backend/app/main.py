from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.auth.routes import router as auth_router
from app.config import get_settings
from app.db import get_engine
from app.events.routes import router as events_router
from app.fleet.agent import router as agent_router
from app.fleet.control import router as drones_router
from app.fleet.control import stations_router
from app.fleet.routes import router as fleet_router
from app.incidents.ingest import router as ingest_router
from app.incidents.routes import router as incidents_router

app = FastAPI(title="Spotter Core API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
for router in (
    auth_router,
    events_router,
    fleet_router,
    incidents_router,
    ingest_router,
    stations_router,
    drones_router,
    agent_router,
):
    app.include_router(router)


@app.get("/health", tags=["ops"])
def health() -> dict[str, str]:
    with get_engine().connect() as conn:
        conn.execute(text("select 1"))
    return {"status": "ok"}
