import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, SecretStr

from app.config import get_settings

router = APIRouter(prefix="/v1/auth", tags=["auth"])
_bearer = HTTPBearer(auto_error=False)
TOKEN_LIFETIME = timedelta(hours=12)


class Supervisor(BaseModel):
    id: str
    email: str
    name: str


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


def _secret(value: SecretStr | None) -> str | None:
    # Blank counts as unset so an empty env var can't match an empty input.
    return value.get_secret_value() if value and value.get_secret_value() else None


def _matches(given: str, expected: str) -> bool:
    # Bytes, because compare_digest raises on non-ASCII str.
    return secrets.compare_digest(given.encode(), expected.encode())


def current_supervisor(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> Supervisor:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not logged in", headers={"WWW-Authenticate": "Bearer"})
    key = _secret(get_settings().jwt_secret)
    if creds is None or key is None:
        raise unauthorized
    try:
        claims = jwt.decode(creds.credentials, key, algorithms=["HS256"], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError:
        raise unauthorized from None
    email = claims.get("email", "")
    return Supervisor(id=claims["sub"], email=email, name=claims.get("name") or email)


def require_worker(x_worker_key: Annotated[str | None, Header()] = None) -> None:
    expected = _secret(get_settings().worker_api_key)
    if x_worker_key is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing worker key")
    if expected is None or not _matches(x_worker_key, expected):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid worker key")


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest) -> TokenResponse:
    s = get_settings()
    key, password = _secret(s.jwt_secret), _secret(s.supervisor_password)
    if key is None or password is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Login is not configured")
    if not (_matches(body.email.lower(), s.supervisor_email.lower()) and _matches(body.password, password)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    now = datetime.now(UTC)
    email = s.supervisor_email.lower()
    claims = {"sub": email, "email": email, "name": s.supervisor_name, "iat": now, "exp": now + TOKEN_LIFETIME}
    return TokenResponse(access_token=jwt.encode(claims, key, algorithm="HS256"))


@router.get("/me", response_model=Supervisor)
def me(supervisor: Annotated[Supervisor, Depends(current_supervisor)]) -> Supervisor:
    return supervisor
