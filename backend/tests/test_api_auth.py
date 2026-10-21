import pytest

WORKER_URL = "/v1/worker/video-sessions/drone1"


def test_login_and_me(api, auth):
    me = api.get("/v1/auth/me", headers=auth).json()
    assert me["email"] == "sup@spotter.dev"


@pytest.mark.parametrize("email, password", [("sup@spotter.dev", "nope"), ("x@y.z", "pw")])
def test_wrong_login(api, email, password):
    assert api.post("/v1/auth/login", json={"email": email, "password": password}).status_code == 401


@pytest.mark.parametrize("url", ["/v1/auth/me", "/v1/events/evt_demo1", "/v1/incidents"])
def test_dashboard_routes_need_login(api, url):
    assert api.get(url).status_code == 401
    assert api.get(url, headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_worker_route_needs_worker_key(api, auth):
    assert api.get(WORKER_URL).status_code == 401
    assert api.get(WORKER_URL, headers={"X-Worker-Key": "wrong"}).status_code == 403
    assert api.get(WORKER_URL, headers=auth).status_code == 401
    assert api.get(WORKER_URL, headers={"X-Worker-Key": "worker-key"}).status_code == 200


def test_worker_key_is_not_a_login(api):
    assert api.get("/v1/incidents", headers={"X-Worker-Key": "worker-key"}).status_code == 401


def _token(claims, secret="test-secret-that-is-at-least-32-bytes"):
    import jwt

    return {"Authorization": f"Bearer {jwt.encode(claims, secret, algorithm='HS256')}"}


@pytest.mark.parametrize(
    "claims",
    [
        {"sub": "sup@spotter.dev"},
        {"exp": 4102444800},
    ],
    ids=["no-exp", "no-sub"],
)
def test_token_must_have_exp_and_sub(api, claims):
    assert api.get("/v1/auth/me", headers=_token(claims)).status_code == 401


def test_token_signed_with_other_secret(api):
    claims = {"sub": "sup@spotter.dev", "exp": 4102444800}
    assert api.get("/v1/auth/me", headers=_token(claims, secret="x" * 40)).status_code == 401


def test_non_ascii_credentials_are_rejected_not_crashed(api):
    assert api.post("/v1/auth/login", json={"email": "é@x.y", "password": "pw"}).status_code == 401
    assert api.post("/v1/auth/login", json={"email": "sup@spotter.dev", "password": "密码"}).status_code == 401


def test_non_ascii_worker_key_is_rejected_not_crashed(api):
    # Headers are latin-1 on the wire; httpx sends the raw bytes.
    assert api.get(WORKER_URL, headers={"X-Worker-Key": "clé".encode()}).status_code == 403


@pytest.mark.parametrize("var", ["JWT_SECRET", "SUPERVISOR_PASSWORD"])
def test_login_refused_until_configured(api, monkeypatch, var):
    from app.config import get_settings

    monkeypatch.setenv(var, "")
    get_settings.cache_clear()
    assert api.post("/v1/auth/login", json={"email": "sup@spotter.dev", "password": ""}).status_code == 503


def test_blank_worker_key_config_rejects_blank_header(api, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("WORKER_API_KEY", "")
    get_settings.cache_clear()
    assert api.get(WORKER_URL, headers={"X-Worker-Key": ""}).status_code == 403


def test_tokens_rejected_when_secret_unset(api, auth, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("JWT_SECRET", "")
    get_settings.cache_clear()
    assert api.get("/v1/auth/me", headers=auth).status_code == 401
