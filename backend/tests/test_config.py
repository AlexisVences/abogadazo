import pytest

from app.core.config import Settings


@pytest.mark.parametrize(
    "given",
    [
        "postgresql://user:pa%40ss@host/db?sslmode=require",
        "postgres://user:pa%40ss@host/db?sslmode=require",
        "postgresql+psycopg://user:pa%40ss@host/db?sslmode=require",
        "  postgresql://user:pa%40ss@host/db?sslmode=require\n",
    ],
)
def test_database_url_always_uses_the_psycopg3_driver(given):
    # Providers hand out plain postgresql:// URLs, which SQLAlchemy would open with psycopg2 (not installed).
    settings = Settings(database_url=given, _env_file=None)
    assert settings.database_url == "postgresql+psycopg://user:pa%40ss@host/db?sslmode=require"


def test_an_explicit_other_driver_is_left_alone():
    url = "postgresql+asyncpg://user:secret@host/db"
    assert Settings(database_url=url, _env_file=None).database_url == url
