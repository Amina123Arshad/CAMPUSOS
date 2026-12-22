from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Column, MetaData, String, Table, URL, func, inspect, select

from app.config import Settings
from app.database import initialize_database, make_engine, make_session_factory
from app.main import create_app
from app.models import Base, RequestType


def _production_settings(database_url: str) -> Settings:
    return Settings(
        database_url=database_url,
        environment="production",
        allowed_origins=frozenset({"http://testserver"}),
        cookie_secure=True,
    )


def _sqlite_url(path: Path) -> str:
    return URL.create("sqlite", database=str(path)).render_as_string(
        hide_password=False
    )


def test_production_startup_rejects_an_unversioned_empty_database(tmp_path):
    database_url = _sqlite_url(tmp_path / "unversioned.sqlite")
    engine = make_engine(database_url)
    app = create_app(_production_settings(database_url), engine=engine)
    try:
        with pytest.raises(RuntimeError, match="python -m alembic upgrade head"):
            with TestClient(app):
                pass

        assert inspect(engine).get_table_names() == []
    finally:
        engine.dispose()


def test_production_startup_accepts_alembic_version_tracking(tmp_path):
    database_url = _sqlite_url(tmp_path / "versioned.sqlite")
    engine = make_engine(database_url)
    Base.metadata.create_all(bind=engine)
    version_table = Table(
        "alembic_version",
        MetaData(),
        Column("version_num", String(32), primary_key=True),
    )
    version_table.create(bind=engine)
    with engine.begin() as connection:
        connection.execute(
            version_table.insert().values(version_num="0007_attendance_management")
        )

    session_factory = make_session_factory(engine)
    app = create_app(_production_settings(database_url), engine=engine)
    try:
        with TestClient(app):
            with session_factory() as session:
                seeded_types = session.scalar(
                    select(func.count()).select_from(RequestType)
                )
        assert seeded_types == 4
    finally:
        engine.dispose()


@pytest.mark.parametrize("environment", ("development", "test"))
def test_nonproduction_still_initializes_an_unversioned_database(
    tmp_path, environment
):
    engine = make_engine(_sqlite_url(tmp_path / (environment + ".sqlite")))
    session_factory = make_session_factory(engine)
    try:
        initialize_database(
            engine,
            session_factory,
            environment=environment,
            allow_demo_departments=False,
        )

        assert inspect(engine).has_table("users")
        assert not inspect(engine).has_table("alembic_version")
        with session_factory() as session:
            assert session.scalar(
                select(func.count()).select_from(RequestType)
            ) == 4
    finally:
        engine.dispose()
