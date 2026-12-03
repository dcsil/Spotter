import io
import json
from datetime import UTC, datetime, timedelta
from urllib.error import HTTPError, URLError

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

WORKER_URL = "/v1/worker/video-sessions/drone1"


def test_login_and_me(api, auth):
    response = api.get("/v1/auth/me", headers=auth)
    assert response.status_code == 200
    assert response.json() == {
        "id": "00000000-0000-4000-8000-000000000001",
        "email": "sup@spotter.dev",
        "name": "Test Supervisor",
    }


@pytest.mark.parametrize("email, password", [("sup@spotter.dev", "nope"), ("x@y.z", "pw")])
def test_wrong_login(api, email, password):
    assert api.post("/v1/auth/login", json={"email": email, "password": password}).status_code == 401


@pytest.mark.parametrize("url", ["/v1/auth/me", "/v1/events/evt_demo1", "/v1/incidents"])
def test_dashboard_routes_need_login(api, url):
    assert api.get(url).status_code == 401
    response = api.get(url, headers={"Authorization": "Bearer garbage"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_worker_route_needs_worker_key(api, auth):
    assert api.get(WORKER_URL).status_code == 401
    assert api.get(WORKER_URL, headers={"X-Worker-Key": "wrong"}).status_code == 403
    assert api.get(WORKER_URL, headers=auth).status_code == 401
    assert api.get(WORKER_URL, headers={"X-Worker-Key": "worker-key"}).status_code == 200


def test_worker_key_is_not_a_login(api):
    assert api.get("/v1/incidents", headers={"X-Worker-Key": "worker-key"}).status_code == 401


@pytest.mark.parametrize("claim", ["exp", "sub", "iss", "aud", "email"])
def test_token_requires_identity_and_expiry(api, supabase_token, claim):
    token = supabase_token(**{claim: None})
    assert api.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


@pytest.mark.parametrize(
    "overrides",
    [
        {"exp": datetime.now(UTC) - timedelta(seconds=1)},
        {"iss": "https://other.supabase.co/auth/v1"},
        {"aud": "other-audience"},
        {"role": "anon"},
        {"sub": "not-a-uuid"},
        {"email": 123},
    ],
    ids=["expired", "wrong-project", "wrong-audience", "anonymous", "invalid-user-id", "invalid-email"],
)
def test_invalid_claims_are_rejected(api, supabase_token, overrides):
    token = supabase_token(**overrides)
    assert api.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_signed_with_other_key(api):
    key = ec.generate_private_key(ec.SECP256R1())
    token = jwt.encode({"sub": "wrong-user"}, key, algorithm="ES256", headers={"kid": "test-key"})
    assert api.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_old_local_hmac_token_is_rejected(api):
    token = jwt.encode({"sub": "sup@spotter.dev"}, "x" * 40, algorithm="HS256")
    assert api.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_other_supabase_users_are_not_supervisors(api, supabase_token):
    token = supabase_token(email="another@spotter.dev")
    assert api.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 403


def test_every_listed_supervisor_gets_in(api, supabase_token, monkeypatch):
    monkeypatch.setenv("SUPERVISOR_EMAIL", "sup@spotter.dev, felix@spotter.ca ,laith@spotter.ca")
    from app.config import get_settings

    get_settings.cache_clear()
    for email in ("sup@spotter.dev", "felix@spotter.ca", "laith@spotter.ca"):
        token = supabase_token(email=email)
        assert api.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    token = supabase_token(email="another@spotter.dev")
    assert api.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 403


def test_login_rejects_valid_but_unauthorized_supabase_user(api, supabase_token, monkeypatch):
    token = supabase_token(email="another@spotter.dev")
    monkeypatch.setattr(
        "app.auth.routes.urlopen", lambda *a, **kw: io.BytesIO(json.dumps({"access_token": token}).encode())
    )
    assert api.post("/v1/auth/login", json={"email": "another@spotter.dev", "password": "pw"}).status_code == 403


def test_non_ascii_credentials_are_rejected_not_crashed(api):
    assert api.post("/v1/auth/login", json={"email": "é@x.y", "password": "pw"}).status_code == 401
    assert api.post("/v1/auth/login", json={"email": "sup@spotter.dev", "password": "密码"}).status_code == 401


def test_non_ascii_worker_key_is_rejected_not_crashed(api):
    # Headers are latin-1 on the wire; httpx sends the raw bytes.
    assert api.get(WORKER_URL, headers={"X-Worker-Key": "clé".encode()}).status_code == 403


@pytest.mark.parametrize("var", ["SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "SUPERVISOR_EMAIL"])
def test_login_refused_until_configured(api, monkeypatch, var):
    from app.config import get_settings

    monkeypatch.setenv(var, "")
    get_settings.cache_clear()
    assert api.post("/v1/auth/login", json={"email": "sup@spotter.dev", "password": "pw"}).status_code == 503


def test_blank_worker_key_config_rejects_blank_header(api, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("WORKER_API_KEY", "")
    get_settings.cache_clear()
    assert api.get(WORKER_URL, headers={"X-Worker-Key": ""}).status_code == 403


def test_tokens_rejected_when_project_unset(api, auth, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("SUPABASE_URL", "")
    get_settings.cache_clear()
    assert api.get("/v1/auth/me", headers=auth).status_code == 503


def test_login_calls_supabase_not_local_password_settings(api, supabase_token, monkeypatch):
    observed = {}

    def request_token(request, **kwargs):
        observed.update(url=request.full_url, key=request.get_header("Apikey"), body=json.loads(request.data))
        return io.BytesIO(json.dumps({"access_token": supabase_token()}).encode())

    monkeypatch.setattr("app.auth.routes.urlopen", request_token)
    response = api.post("/v1/auth/login", json={"email": "sup@spotter.dev", "password": "pw"})
    assert response.status_code == 200
    assert observed == {
        "url": "https://test.supabase.co/auth/v1/token?grant_type=password",
        "key": "test-publishable-key",
        "body": {"email": "sup@spotter.dev", "password": "pw"},
    }


@pytest.mark.parametrize(
    "error", [URLError("unreachable"), TimeoutError(), HTTPError("https://test", 500, "down", {}, None)]
)
def test_auth_service_failure_does_not_expose_upstream_details(api, monkeypatch, error):
    def unavailable(*args, **kwargs):
        raise error

    monkeypatch.setattr("app.auth.routes.urlopen", unavailable)
    response = api.post("/v1/auth/login", json={"email": "sup@spotter.dev", "password": "pw"})
    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication service unavailable"}


def test_jwks_outage_fails_closed(api, auth, monkeypatch):
    from app.auth.routes import jwks_client

    def unavailable(self, token):
        raise jwt.PyJWKClientConnectionError("upstream details")

    monkeypatch.setattr(jwt.PyJWKClient, "get_signing_key_from_jwt", unavailable)
    jwks_client.cache_clear()
    response = api.get("/v1/auth/me", headers=auth)
    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication service unavailable"}


def test_profile_metadata_cannot_crash_auth(api, supabase_token):
    token = supabase_token(user_metadata={"name": {"invalid": "type"}})
    response = api.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["name"] == "sup@spotter.dev"
