import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.mark.parametrize(
    "url",
    ["postgres://u:p@db.supabase.co:5432/postgres", "postgresql://u:p@db.supabase.co:5432/postgres"],
)
def test_database_url_uses_psycopg(url):
    assert (
        Settings(database_url=url).database_url
        == "postgresql+psycopg://u:p@db.supabase.co:5432/postgres?sslmode=require"
    )


def test_explicit_driver_untouched():
    assert Settings(database_url="sqlite:///x.db").database_url == "sqlite:///x.db"


def test_blank_s3_endpoint_means_aws():
    assert Settings(s3_endpoint_url="").s3_endpoint_url is None


def test_migration_url_uses_psycopg():
    settings = Settings(_env_file=None, direct_url="postgresql://u:p@db.example:5432/postgres")
    assert settings.direct_url == "postgresql+psycopg://u:p@db.example:5432/postgres"


def test_blank_migration_url_is_unset():
    assert Settings(_env_file=None, direct_url="").direct_url is None


@pytest.mark.parametrize("mode", ["disable", "allow", "prefer"])
def test_supabase_connections_require_tls(mode):
    url = f"postgresql://u:p@aws-1-ca-central-1.pooler.supabase.com:6543/postgres?sslmode={mode}"
    assert Settings(_env_file=None, database_url=url).database_url.endswith("sslmode=require")


def test_certificate_verification_is_preserved():
    url = "postgresql://u:p@db.example.supabase.co:5432/postgres?sslmode=verify-full"
    assert Settings(_env_file=None, database_url=url).database_url.endswith("sslmode=verify-full")


def test_prisma_pooler_option_is_not_sent_to_psycopg():
    settings = Settings(
        _env_file=None, database_url="postgresql://u:p@db.example:6543/postgres?pgbouncer=true&sslmode=require"
    )
    assert settings.database_url == "postgresql+psycopg://u:p@db.example:6543/postgres?sslmode=require"


@pytest.mark.parametrize("hfov", ["0", "-10", "180", "200"])
def test_impossible_field_of_view_is_refused(monkeypatch, hfov):
    monkeypatch.setenv("CAMERA_HFOV_DEG", f'{{"DJI Mini 4 Pro": {hfov}}}')
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
