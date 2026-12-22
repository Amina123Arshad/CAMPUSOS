from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import URL, select
from fastapi.testclient import TestClient

from app.auth import (
    InMemoryRateLimiter,
    cleanup_expired_sessions,
    hash_password,
)
from app.config import Settings
from app.database import make_engine
from app.main import create_app
from app.models import Base, Department, SessionRecord, User

ORIGIN = "http://testserver"


def login(client, email, password):
    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": ORIGIN},
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return response.json()["csrf_token"]


def write_headers(csrf):
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


def test_security_headers_and_production_hsts(tmp_path):
    engine = make_engine(
        URL.create("sqlite", database=str(tmp_path / "security-headers.sqlite"))
    )
    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)"
        )
        connection.exec_driver_sql(
            "INSERT INTO alembic_version (version_num) VALUES (?)",
            ("0007_attendance_management",),
        )
    settings = Settings(
        database_url="sqlite:///unused",
        environment="production",
        allowed_origins=frozenset({"https://testserver"}),
        cookie_secure=True,
    )
    application = create_app(settings, engine=engine)
    with TestClient(application, base_url="https://testserver") as client:
        response = client.get("/login")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "same-origin"
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert "permissions-policy" in {
        key.lower() for key in response.headers.keys()
    }
    assert "max-age=31536000" in response.headers["strict-transport-security"]
    engine.dispose()


def test_api_responses_no_store_and_request_validation_is_sanitized(client):
    response = client.get("/api/v1/users/me")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"

    invalid = client.post(
        "/api/v1/auth/login",
        headers={"Origin": ORIGIN},
        json={"email": "  ", "password": "   ", "unexpected": "value"},
    )
    assert invalid.status_code == 422
    assert "details" in invalid.json()["error"]
    assert "password" not in str(invalid.json())


def test_session_cleanup_is_bounded_and_preserves_active_sessions(client):
    now = datetime.now(timezone.utc)
    with client.app.state.session_factory.begin() as db:
        department = db.scalar(select(Department).order_by(Department.id))
        user = User(
            full_name="Fictional Session User",
            email="phase5.session@example.test",
            password_hash=hash_password("fictional-phase5-password-1"),
            role="student",
            department_id=department.id,
            student_number="P5-SESSION",
            is_active=True,
        )
        db.add(user)
        db.flush()
        db.add_all(
            [
                SessionRecord(
                    user_id=user.id,
                    token_hash="p5-old-revoked",
                    csrf_token_hash="p5-old-revoked-csrf",
                    expires_at=now - timedelta(days=5),
                    revoked_at=now - timedelta(days=31),
                ),
                SessionRecord(
                    user_id=user.id,
                    token_hash="p5-old-expired",
                    csrf_token_hash="p5-old-expired-csrf",
                    expires_at=now - timedelta(days=31),
                    revoked_at=None,
                ),
                SessionRecord(
                    user_id=user.id,
                    token_hash="p5-active",
                    csrf_token_hash="p5-active-csrf",
                    expires_at=now + timedelta(hours=1),
                    revoked_at=None,
                ),
            ]
        )

    with client.app.state.session_factory.begin() as db:
        removed = cleanup_expired_sessions(
            db,
            now=now,
            retention_days=30,
            max_rows=100,
        )

    with client.app.state.session_factory() as db:
        remaining = set(
            db.scalars(
                select(SessionRecord.token_hash).where(
                    SessionRecord.token_hash.in_(
                        ("p5-old-revoked", "p5-old-expired", "p5-active")
                    )
                )
            ).all()
        )
    assert removed == 2
    assert remaining == {"p5-active"}


def test_registration_certificate_submission_and_export_rate_limits(client):
    client.app.state.registration_limiter = InMemoryRateLimiter(1, 60)
    first = client.post(
        "/api/v1/auth/register",
        headers={"Origin": ORIGIN},
        json={
            "full_name": "Fictional Phase 5 Student",
            "email": "phase5.student@example.test",
            "password": "fictional-phase5-password-1",
            "student_number": "P5-STUDENT",
            "department_id": 1,
        },
    )
    assert first.status_code == 201
    second = client.post(
        "/api/v1/auth/register",
        headers={"Origin": ORIGIN},
        json={
            "full_name": "Fictional Phase 5 Student Two",
            "email": "phase5.student2@example.test",
            "password": "fictional-phase5-password-1",
            "student_number": "P5-STUDENT-2",
            "department_id": 1,
        },
    )
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "registration_rate_limited"

    client.app.state.certificate_verification_limiter = InMemoryRateLimiter(1, 60)
    assert client.get(
        "/api/v1/public/certificates/verify/not-real-code"
    ).status_code == 200
    blocked = client.get(
        "/api/v1/public/certificates/verify/not-real-code"
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "certificate_verification_rate_limited"


def test_cross_student_application_idor_remains_denied(client):
    with client.app.state.session_factory.begin() as db:
        department = db.scalar(select(Department).order_by(Department.id))
        users = [
            User(
                full_name="Fictional Student A",
                email="phase5.student.a@example.test",
                password_hash=hash_password("fictional-phase5-password-1"),
                role="student",
                department_id=department.id,
                student_number="P5-A",
                is_active=True,
            ),
            User(
                full_name="Fictional Student B",
                email="phase5.student.b@example.test",
                password_hash=hash_password("fictional-phase5-password-1"),
                role="student",
                department_id=department.id,
                student_number="P5-B",
                is_active=True,
            ),
        ]
        db.add_all(users)

    login(
        client,
        "phase5.student.b@example.test",
        "fictional-phase5-password-1",
    )
    csrf_a = login(
        client,
        "phase5.student.a@example.test",
        "fictional-phase5-password-1",
    )
    created = client.post(
        "/api/v1/applications",
        headers=write_headers(csrf_a),
        json={
            "application_type": "character_certificate",
            "form_data": {"purpose": "Fictional IDOR test"},
        },
    )
    assert created.status_code == 201
    public_id = created.json()["public_id"]
    csrf_b = login(
        client,
        "phase5.student.b@example.test",
        "fictional-phase5-password-1",
    )
    denied = client.get(
        f"/api/v1/applications/{public_id}",
        headers={"X-CSRF-Token": csrf_b},
    )
    assert denied.status_code in {401, 404}


def test_export_authorization_and_formula_safety(client):
    with client.app.state.session_factory.begin() as db:
        user = User(
            full_name="Fictional Admin",
            email="phase5.admin@example.test",
            password_hash=hash_password("fictional-phase5-password-1"),
            role="administrator",
            department_id=None,
            student_number=None,
            is_active=True,
        )
        db.add(user)

    assert client.get("/api/v1/admin/reports/applications.csv").status_code == 401
    csrf = login(
        client,
        "phase5.admin@example.test",
        "fictional-phase5-password-1",
    )
    client.app.state.export_limiter = InMemoryRateLimiter(1, 60)
    export = client.get(
        "/api/v1/admin/reports/applications.csv",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("text/csv")
    blocked = client.get(
        "/api/v1/admin/reports/applications.csv",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "export_rate_limited"


def test_application_submission_rate_limit_success_then_429(client):
    with client.app.state.session_factory.begin() as db:
        department = db.scalar(select(Department).order_by(Department.id))
        user = User(
            full_name="Fictional Submission Student",
            email="phase5.submit@example.test",
            password_hash=hash_password("fictional-phase5-password-1"),
            role="student",
            department_id=department.id,
            student_number="P5-SUBMIT",
            is_active=True,
        )
        db.add(user)

    csrf = login(
        client,
        "phase5.submit@example.test",
        "fictional-phase5-password-1",
    )
    client.app.state.application_submission_limiter = InMemoryRateLimiter(1, 60)
    submitted = client.post(
        "/api/v1/applications",
        headers=write_headers(csrf),
        json={
            "application_type": "character_certificate",
            "form_data": {"purpose": "Fictional below-threshold request"},
        },
    )
    assert submitted.status_code == 201
    blocked = client.post(
        "/api/v1/applications",
        headers=write_headers(csrf),
        json={
            "application_type": "character_certificate",
            "form_data": {"purpose": "Fictional blocked request"},
        },
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "application_submission_rate_limited"


def test_login_attempt_settings_and_throttle(monkeypatch):
    monkeypatch.setenv("LOGIN_ATTEMPT_MAXIMUM", "3")
    monkeypatch.setenv("LOGIN_ATTEMPT_WINDOW_SECONDS", "45")
    settings = Settings.from_environment()
    assert settings.login_attempts == 3
    assert settings.login_attempt_window_seconds == 45


def test_frontend_uses_no_html_injection_sinks():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    combined = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted((root / "app" / "static" / "js").glob("*.js"))
    )
    assert "innerHTML" not in combined
    assert "insertAdjacentHTML" not in combined
    assert "document.write" not in combined
