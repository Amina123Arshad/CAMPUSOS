from __future__ import annotations

import pytest
from sqlalchemy.engine import make_url

from app.config import Settings


def _clear_database_environment(monkeypatch):
    for name in (
        "CAMPUSOS_ENVIRONMENT",
        "CAMPUSOS_DATABASE_URL",
        "DATABASE_URL",
        "CAMPUSOS_ALLOWED_ORIGINS",
        "CAMPUSOS_COOKIE_SECURE",
    ):
        monkeypatch.delenv(name, raising=False)


def test_railway_database_url_is_used_as_fallback(monkeypatch):
    _clear_database_environment(monkeypatch)
    monkeypatch.setenv("CAMPUSOS_ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", "postgres://user@db.example:5432/campus")

    settings = Settings.from_environment()

    assert settings.database_url == (
        "postgresql+psycopg://user@db.example:5432/campus"
    )


def test_campusos_database_url_takes_precedence(monkeypatch):
    _clear_database_environment(monkeypatch)
    monkeypatch.setenv("CAMPUSOS_DATABASE_URL", "sqlite:///preferred.db")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///railway.db")

    settings = Settings.from_environment()

    assert settings.database_url == "sqlite:///preferred.db"


@pytest.mark.parametrize(
    "scheme",
    ("postgres", "postgresql", "postgresql+psycopg"),
)
def test_postgresql_url_formats_are_normalized_without_losing_components(
    monkeypatch, scheme
):
    _clear_database_environment(monkeypatch)
    database_url = (
        f"{scheme}://campus:encoded%40pass@db.example:5432/campus"
        "?sslmode=require&application_name=campus"
    )
    monkeypatch.setenv("CAMPUSOS_DATABASE_URL", database_url)

    normalized = Settings.from_environment().database_url
    parsed = make_url(normalized)
    expected = make_url(database_url)
    if expected.drivername in {"postgres", "postgresql"}:
        expected = expected.set(drivername="postgresql+psycopg")

    if parsed != expected:
        pytest.fail("Normalized PostgreSQL URL did not preserve its components")
    if (
        make_url(database_url).drivername == "postgresql+psycopg"
        and normalized != database_url
    ):
        pytest.fail("The psycopg PostgreSQL URL should remain unchanged")
    if (
        parsed.drivername != "postgresql+psycopg"
        or parsed.username != "campus"
        or parsed.password != "encoded@pass"
        or parsed.host != "db.example"
        or parsed.port != 5432
        or parsed.database != "campus"
        or parsed.query != {"sslmode": "require", "application_name": "campus"}
    ):
        pytest.fail("Parsed PostgreSQL URL did not preserve its components")


@pytest.mark.parametrize("environment", ("development", "test"))
def test_sqlite_is_the_default_without_a_database_url(monkeypatch, environment):
    _clear_database_environment(monkeypatch)
    monkeypatch.setenv("CAMPUSOS_ENVIRONMENT", environment)

    settings = Settings.from_environment()

    assert settings.database_url == "sqlite:///./campusos.db"


def test_production_still_requires_origins_and_secure_cookies(monkeypatch):
    _clear_database_environment(monkeypatch)
    monkeypatch.setenv("CAMPUSOS_ENVIRONMENT", "production")
    monkeypatch.setenv("CAMPUSOS_DATABASE_URL", "sqlite:///production.db")
    monkeypatch.setenv("CAMPUSOS_COOKIE_SECURE", "true")

    with pytest.raises(ValueError, match="CAMPUSOS_ALLOWED_ORIGINS"):
        Settings.from_environment()

    monkeypatch.setenv("CAMPUSOS_ALLOWED_ORIGINS", "https://campus.example")
    monkeypatch.setenv("CAMPUSOS_COOKIE_SECURE", "false")
    with pytest.raises(ValueError, match="CAMPUSOS_COOKIE_SECURE=true"):
        Settings.from_environment()


def test_production_requires_one_of_the_database_url_variables(monkeypatch):
    _clear_database_environment(monkeypatch)
    monkeypatch.setenv("CAMPUSOS_ENVIRONMENT", "production")
    monkeypatch.setenv("CAMPUSOS_ALLOWED_ORIGINS", "https://campus.example")
    monkeypatch.setenv("CAMPUSOS_COOKIE_SECURE", "true")

    with pytest.raises(ValueError) as error:
        Settings.from_environment()

    message = str(error.value)
    assert "CAMPUSOS_DATABASE_URL" in message
    assert "DATABASE_URL" in message
