from functools import cache
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    """Backend settings, read from the environment or a .env file (backend/.env wins over the repo root .env)."""

    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str = Field(default="postgresql+psycopg://spotter:spotter@localhost:5432/spotter", repr=False)
    direct_url: str | None = Field(default=None, repr=False)

    # S3-compatible snapshot bucket: SeaweedFS locally, Supabase Storage or S3 when deployed.
    s3_endpoint_url: str | None = "http://localhost:8333"
    s3_region: str = "us-east-1"
    s3_access_key_id: SecretStr | None = None
    s3_secret_access_key: SecretStr | None = None
    s3_bucket: str = "spotter-snapshots"

    # Login and the worker key are refused until these are set.
    # Comma-separated: every operator on the team logs in with their own Supabase account.
    supervisor_email: str = ""
    supabase_url: str = ""
    supabase_publishable_key: SecretStr | None = None
    supabase_jwks_url: str | None = None
    worker_api_key: SecretStr | None = None
    # Drone adapters fly drones, so they get their own key instead of the worker's.
    drone_agent_key: SecretStr | None = None
    # Media gateway (MediaMTX) as the adapter's drone and the workers reach it: video is published by WHIP
    # to {media_whip_url}/{stream_path}/whip and read back at {media_rtsp_url}/{stream_path}.
    media_whip_url: str = "http://localhost:8889"
    media_rtsp_url: str = "rtsp://localhost:8554"
    cors_origins: list[str] = ["http://localhost:5173"]
    # Horizontal field of view of each drone model's video, by the model name its adapter registers. Workers place
    # alerts on the ground only for models listed here. Mini 4 Pro: measured on three straight-down hovers against
    # satellite landmarks (64.1 at both 69.5 m and 77 m); DJI's spec works out to 69.7, but video is cropped.
    camera_hfov_deg: dict[str, Annotated[float, Field(gt=0, lt=180)]] = {"DJI Mini 4 Pro": 64.0}

    @field_validator("database_url", "direct_url", mode="before")
    @classmethod
    def use_psycopg_driver(cls, url: str | None) -> str | None:
        # Supabase and most hosts hand out postgres:// URLs; SQLAlchemy needs the driver named.
        if not url:
            return None
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                url = "postgresql+psycopg://" + url.removeprefix(prefix)
                break
        if url.startswith("postgresql+psycopg://"):
            parsed = make_url(url).difference_update_query(["pgbouncer"])
            if (parsed.host or "").endswith((".supabase.com", ".supabase.co")) and parsed.query.get("sslmode") not in (
                "verify-ca",
                "verify-full",
            ):
                parsed = parsed.update_query_dict({"sslmode": "require"})
            return parsed.render_as_string(hide_password=False)
        return url

    @field_validator("s3_endpoint_url")
    @classmethod
    def blank_endpoint_means_aws(cls, url: str | None) -> str | None:
        return url or None


@cache
def get_settings() -> Settings:
    return Settings()
