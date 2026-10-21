from functools import cache

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Backend settings, read from the environment or a .env file (backend/.env wins over the repo root .env)."""

    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str = "postgresql+psycopg://spotter:spotter@localhost:5432/spotter"

    # S3-compatible snapshot bucket: SeaweedFS locally, Supabase Storage or S3 when deployed.
    s3_endpoint_url: str | None = "http://localhost:8333"
    s3_region: str = "us-east-1"
    s3_access_key_id: SecretStr | None = None
    s3_secret_access_key: SecretStr | None = None
    s3_bucket: str = "spotter-snapshots"

    # Login and the worker key are refused until these are set.
    supervisor_email: str = "supervisor@spotter.dev"
    supervisor_password: SecretStr | None = None
    supervisor_name: str = "Supervisor"
    jwt_secret: SecretStr | None = None
    worker_api_key: SecretStr | None = None
    cors_origins: list[str] = ["http://localhost:5173"]

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, url: str) -> str:
        # Supabase and most hosts hand out postgres:// URLs; SQLAlchemy needs the driver named.
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url

    @field_validator("s3_endpoint_url")
    @classmethod
    def blank_endpoint_means_aws(cls, url: str | None) -> str | None:
        return url or None


@cache
def get_settings() -> Settings:
    return Settings()
