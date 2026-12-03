import json
import secrets
from functools import cache
from ssl import create_default_context
from typing import Annotated
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import UUID

import certifi
import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, SecretStr

from app.config import get_settings

router = APIRouter(prefix="/v1/auth", tags=["auth"])
_bearer = HTTPBearer(auto_error=False)
_tls_context = create_default_context(cafile=certifi.where())


class Supervisor(BaseModel):
    id: str
    email: str
    name: str


class LoginRequest(BaseModel):
    email: str
    password: SecretStr


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


def _secret(value: SecretStr | None) -> str | None:
    # Blank counts as unset so an empty env var can't match an empty input.
    return value.get_secret_value() if value and value.get_secret_value() else None


def _matches(given: str, expected: str) -> bool:
    # Bytes, because compare_digest raises on non-ASCII str.
    return secrets.compare_digest(given.encode(), expected.encode())


def _issuer() -> str:
    s = get_settings()
    url = urlsplit(s.supabase_url)
    if url.scheme != "https" or not url.netloc or url.username or url.query or url.fragment or not s.supervisor_email:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Supabase authentication is not configured")
    return f"{s.supabase_url.rstrip('/')}/auth/v1"


@cache
def jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, lifespan=600, timeout=5, ssl_context=_tls_context)


def _supervisor(token: str) -> Supervisor:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not logged in", headers={"WWW-Authenticate": "Bearer"})
    s = get_settings()
    issuer = _issuer()
    try:
        key = jwks_client(s.supabase_jwks_url or f"{issuer}/.well-known/jwks.json").get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["ES256", "RS256"],
            audience="authenticated",
            issuer=issuer,
            options={"require": ["exp", "sub", "iss", "aud", "email"]},
        )
        user_id = str(UUID(claims["sub"]))
        email = claims["email"]
        if not isinstance(email, str) or claims.get("role") != "authenticated":
            raise unauthorized
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Authentication service unavailable") from None
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
        raise unauthorized from None
    # Comma-separated list, so every operator on the team can log in as themselves.
    allowed = [e.strip().lower() for e in s.supervisor_email.split(",") if e.strip()]
    if not any(_matches(email.lower(), expected) for expected in allowed):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Supervisor access required")
    metadata = claims.get("user_metadata")
    name = metadata.get("name") if isinstance(metadata, dict) else None
    return Supervisor(id=user_id, email=email, name=name if isinstance(name, str) and name else email)


def current_supervisor(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> Supervisor:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not logged in", headers={"WWW-Authenticate": "Bearer"})
    return _supervisor(creds.credentials)


def require_worker(x_worker_key: Annotated[str | None, Header()] = None) -> None:
    expected = _secret(get_settings().worker_api_key)
    if x_worker_key is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing worker key")
    if expected is None or not _matches(x_worker_key, expected):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid worker key")


def require_drone_agent(x_agent_key: Annotated[str | None, Header()] = None) -> None:
    expected = _secret(get_settings().drone_agent_key)
    if x_agent_key is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing drone agent key")
    if expected is None or not _matches(x_agent_key, expected):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid drone agent key")


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest) -> TokenResponse:
    issuer = _issuer()
    key = _secret(get_settings().supabase_publishable_key)
    if key is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Supabase authentication is not configured")
    request = Request(
        f"{issuer}/token?grant_type=password",
        data=json.dumps({"email": body.email, "password": body.password.get_secret_value()}).encode(),
        headers={"apikey": key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=10, context=_tls_context) as response:
            token = json.load(response)["access_token"]
        if not isinstance(token, str):
            raise ValueError
    except HTTPError as exc:
        if exc.code in (400, 401, 422):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password") from None
        if exc.code == 429:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many login attempts") from None
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Authentication service unavailable") from None
    except (URLError, TimeoutError, OSError, ValueError, KeyError, TypeError):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Authentication service unavailable") from None
    _supervisor(token)
    return TokenResponse(access_token=token)


@router.get("/me", response_model=Supervisor)
def me(supervisor: Annotated[Supervisor, Depends(current_supervisor)]) -> Supervisor:
    return supervisor
