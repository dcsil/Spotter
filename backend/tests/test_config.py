import pytest

from app.config import Settings


@pytest.mark.parametrize(
    "url",
    ["postgres://u:p@db.supabase.co:5432/postgres", "postgresql://u:p@db.supabase.co:5432/postgres"],
)
def test_database_url_uses_psycopg(url):
    assert Settings(database_url=url).database_url == "postgresql+psycopg://u:p@db.supabase.co:5432/postgres"


def test_explicit_driver_untouched():
    assert Settings(database_url="sqlite:///x.db").database_url == "sqlite:///x.db"


def test_blank_s3_endpoint_means_aws():
    assert Settings(s3_endpoint_url="").s3_endpoint_url is None
