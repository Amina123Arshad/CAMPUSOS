from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import URL

from app.config import Settings
from app.database import make_engine
from app.main import create_app


@pytest.fixture
def client(tmp_path) -> Iterator[TestClient]:
    engine = make_engine(
        URL.create("sqlite", database=str(tmp_path / "isolated-test.sqlite"))
    )
    settings = Settings(
        database_url="sqlite:///unused-test-setting.sqlite",
        allowed_origins=frozenset({"http://testserver"}),
        session_ttl_seconds=8 * 60 * 60,
        cookie_secure=False,
        max_request_bytes=64 * 1024,
    )
    application = create_app(settings, engine=engine)
    with TestClient(application) as test_client:
        yield test_client
    engine.dispose()
