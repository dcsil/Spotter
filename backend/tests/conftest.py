from collections.abc import Iterator

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

import app.models  # noqa: F401  registers tables
from app.seed import DEFAULT_CONFIG, load_config
from app.seed_config import SeedConfig


@pytest.fixture
def engine() -> Iterator[sa.Engine]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @sa.event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):  # SQLite ignores foreign keys unless asked
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    SQLModel.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine: sa.Engine) -> Iterator[Session]:
    with Session(engine) as session:
        yield session


@pytest.fixture
def demo_config() -> SeedConfig:
    return load_config(DEFAULT_CONFIG)


@pytest.fixture
def api(engine, session, demo_config, monkeypatch):
    """TestClient against the seeded demo config, with a mocked snapshot bucket."""
    import boto3
    from fastapi.testclient import TestClient
    from moto import mock_aws

    from app.config import get_settings
    from app.db import get_session
    from app.incidents.routes import snapshot_store
    from app.main import app
    from app.seed import seed
    from app.storage import SnapshotStore

    monkeypatch.setenv("SUPERVISOR_EMAIL", "sup@spotter.dev")
    monkeypatch.setenv("SUPERVISOR_PASSWORD", "pw")
    monkeypatch.setenv("WORKER_API_KEY", "worker-key")
    monkeypatch.setenv("JWT_SECRET", "test-secret-that-is-at-least-32-bytes")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    get_settings.cache_clear()
    seed(session, demo_config)

    def override_session():
        with Session(engine) as s:
            yield s

    with mock_aws():
        store = SnapshotStore(boto3.client("s3", region_name="us-east-1"), "spotter-test")
        store.ensure_bucket()
        app.dependency_overrides[get_session] = override_session
        app.dependency_overrides[snapshot_store] = lambda: store
        with TestClient(app) as client:
            client.store = store
            yield client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


@pytest.fixture
def auth(api) -> dict[str, str]:
    token = api.post("/v1/auth/login", json={"email": "sup@spotter.dev", "password": "pw"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
