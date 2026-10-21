import io
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from urllib.error import HTTPError

import jwt
import pytest
import sqlalchemy as sa
from cryptography.hazmat.primitives.asymmetric import ec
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
def signing_key():
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def supabase_token(signing_key):
    def issue(**overrides):
        claims = {
            "sub": "00000000-0000-4000-8000-000000000001",
            "email": "sup@spotter.dev",
            "role": "authenticated",
            "iss": "https://test.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": datetime.now(UTC) + timedelta(hours=1),
            "user_metadata": {"name": "Test Supervisor"},
        } | overrides
        return jwt.encode(
            {k: v for k, v in claims.items() if v is not None},
            signing_key,
            algorithm="ES256",
            headers={"kid": "test-key"},
        )

    return issue


@pytest.fixture
def api(engine, session, demo_config, monkeypatch, signing_key, supabase_token):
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
    monkeypatch.setenv("SUPABASE_URL", "https://test.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "test-publishable-key")
    monkeypatch.setenv("SUPABASE_JWKS_URL", "https://test.supabase.co/auth/v1/.well-known/jwks.json")
    monkeypatch.setenv("WORKER_API_KEY", "worker-key")
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(signing_key.public_key())) | {"kid": "test-key", "alg": "ES256"}
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: {"keys": [jwk]})

    def auth_response(request, **kwargs):
        credentials = json.loads(request.data)
        if credentials != {"email": "sup@spotter.dev", "password": "pw"}:
            raise HTTPError(request.full_url, 400, "Bad credentials", {}, None)
        return io.BytesIO(json.dumps({"access_token": supabase_token(), "token_type": "bearer"}).encode())

    monkeypatch.setattr("app.auth.routes.urlopen", auth_response)
    from app.auth.routes import jwks_client

    jwks_client.cache_clear()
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
