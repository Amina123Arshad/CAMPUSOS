from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.auth import hash_password
from app.models import Department, SessionRecord, User

ORIGIN = "http://testserver"


def register(client, *, email="student@example.test", student_number="S-1001", **extra):
    department_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    payload = {
        "full_name": "Demo Student",
        "email": email,
        "password": "demo-student-password-12",
        "student_number": student_number,
        "department_id": department_id,
        **extra,
    }
    return client.post(
        "/api/v1/auth/register", json=payload, headers={"Origin": ORIGIN}
    )


def login(
    client,
    email="student@example.test",
    password="demo-student-password-12",
    expected_role=None,
):
    payload = {"email": email, "password": password}
    if expected_role is not None:
        payload["expected_role"] = expected_role
    return client.post(
        "/api/v1/auth/login",
        json=payload,
        headers={"Origin": ORIGIN},
    )


def test_student_registration_normalizes_email_and_hashes_password(client):
    response = register(client, email="  STUDENT@EXAMPLE.TEST ")

    assert response.status_code == 201
    assert response.json()["user"]["role"] == "student"
    assert response.json()["user"]["email"] == "student@example.test"
    with client.app.state.session_factory() as db:
        user = db.scalar(select(User).where(User.email == "student@example.test"))
        assert user is not None
        assert user.password_hash != "demo-student-password-12"
        assert user.password_hash.startswith("$argon2")


def test_registration_rejects_duplicate_email_and_student_number(client):
    assert register(client).status_code == 201
    duplicate_email = register(client, student_number="S-1002")
    duplicate_number = register(
        client, email="other@example.test", student_number="S-1001"
    )

    assert duplicate_email.status_code == 409
    assert duplicate_number.status_code == 409


def test_registration_rejects_role_assignment_and_missing_origin(client):
    privileged_role_attempts = [
        register(client, email=f"{role}@example.test", role=role)
        for role in ("reviewer", "administrator")
    ]
    missing_origin = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Another Student",
            "email": "another@example.test",
            "password": "demo-student-password-12",
            "student_number": "S-1002",
            "department_id": 1,
        },
    )

    assert all(response.status_code == 422 for response in privileged_role_attempts)
    assert missing_origin.status_code == 403


def test_login_sets_http_only_cookie_and_only_hashes_are_stored(client):
    register(client)
    response = login(client)

    assert response.status_code == 200
    cookie = client.cookies.get("campusos_session")
    assert cookie
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "samesite=lax" in response.headers["set-cookie"].lower()
    csrf_token = response.json()["csrf_token"]
    with client.app.state.session_factory() as db:
        saved = db.scalar(select(SessionRecord))
        assert saved is not None
        assert saved.token_hash != cookie
        assert saved.csrf_token_hash != csrf_token


def test_invalid_credentials_are_generic_and_throttled(client):
    register(client)
    for _ in range(5):
        response = login(client, password="wrong-password")
        assert response.status_code == 401
        assert response.json()["error"]["message"] == (
            "Email or password is incorrect, or does not match the selected portal."
        )

    throttled = login(client, password="wrong-password")
    assert throttled.status_code == 429
    assert throttled.json()["error"]["code"] == "login_throttled"


def test_logout_revokes_session_and_protected_access(client):
    register(client)
    signed_in = login(client)
    csrf = signed_in.json()["csrf_token"]

    response = client.post(
        "/api/v1/auth/logout",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )

    assert response.status_code == 204
    assert client.get("/api/v1/auth/session").status_code == 401
    with client.app.state.session_factory() as db:
        saved = db.scalar(select(SessionRecord))
        assert saved.revoked_at is not None


def test_missing_or_invalid_csrf_is_rejected(client):
    register(client)
    csrf = login(client).json()["csrf_token"]
    missing = client.patch(
        "/api/v1/users/me",
        json={"full_name": "Updated Name"},
        headers={"Origin": ORIGIN},
    )
    invalid = client.patch(
        "/api/v1/users/me",
        json={"full_name": "Updated Name"},
        headers={"Origin": ORIGIN, "X-CSRF-Token": "invalid"},
    )
    invalid_origin = client.patch(
        "/api/v1/users/me",
        json={"full_name": "Updated Name"},
        headers={"Origin": "https://attacker.example", "X-CSRF-Token": csrf},
    )

    assert missing.status_code == 403
    assert invalid.status_code == 403
    assert invalid_origin.status_code == 403
    assert invalid_origin.json()["error"]["code"] == "origin_invalid"


def test_session_expiration_is_enforced(client):
    register(client)
    login(client)
    with client.app.state.session_factory() as db:
        saved = db.scalar(select(SessionRecord))
        saved.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()

    assert client.get("/api/v1/auth/session").status_code == 401


def test_shared_login_restores_all_three_roles(client):
    with client.app.state.session_factory.begin() as db:
        department = db.scalar(select(Department).order_by(Department.id))
        for role, email, student_number in (
            ("student", "role.student@example.test", "ROLE-STUDENT"),
            ("reviewer", "role.reviewer@example.test", None),
            ("administrator", "role.admin@example.test", None),
        ):
            db.add(
                User(
                    full_name=f"Synthetic {role.title()}",
                    email=email,
                    password_hash=hash_password("fictional-role-password-1"),
                    role=role,
                    department_id=department.id if role != "administrator" else None,
                    student_number=student_number,
                    is_active=True,
                )
            )

    for role, email in (
        ("student", "role.student@example.test"),
        ("reviewer", "role.reviewer@example.test"),
        ("administrator", "role.admin@example.test"),
    ):
        response = login(
            client,
            email,
            "fictional-role-password-1",
            expected_role=role,
        )
        assert response.status_code == 200
        assert response.json()["user"]["role"] == role
        session = client.get("/api/v1/auth/session")
        assert session.status_code == 200
        assert session.json()["user"]["role"] == role
        client.post(
            "/api/v1/auth/logout",
            headers={
                "Origin": ORIGIN,
                "X-CSRF-Token": response.json()["csrf_token"],
            },
        )


def test_login_rejects_mismatched_portal_without_creating_session(client):
    with client.app.state.session_factory.begin() as db:
        department = db.scalar(select(Department).order_by(Department.id))
        accounts = (
            ("student", "portal.student@example.test", "PORTAL-STUDENT", department.id),
            ("reviewer", "portal.reviewer@example.test", None, department.id),
            ("administrator", "portal.admin@example.test", None, None),
        )
        for role, email, student_number, department_id in accounts:
            db.add(
                User(
                    full_name=f"Portal Test {role.title()}",
                    email=email,
                    password_hash=hash_password("fictional-role-password-2"),
                    role=role,
                    department_id=department_id,
                    student_number=student_number,
                    is_active=True,
                )
            )

    mismatches = (
        ("portal.student@example.test", "reviewer"),
        ("portal.student@example.test", "administrator"),
        ("portal.reviewer@example.test", "student"),
        ("portal.admin@example.test", "reviewer"),
    )
    for email, expected_role in mismatches:
        response = login(
            client,
            email,
            "fictional-role-password-2",
            expected_role=expected_role,
        )
        assert response.status_code == 401
        assert response.json()["error"]["message"] == (
            "Email or password is incorrect, or does not match the selected portal."
        )
        assert client.cookies.get("campusos_session") is None

    with client.app.state.session_factory() as db:
        assert db.scalar(select(SessionRecord.id)) is None

    for role, email in (
        ("student", "portal.student@example.test"),
        ("reviewer", "portal.reviewer@example.test"),
        ("administrator", "portal.admin@example.test"),
    ):
        response = login(
            client,
            email,
            "fictional-role-password-2",
            expected_role=role,
        )
        assert response.status_code == 200
        assert response.json()["user"]["role"] == role
        client.post(
            "/api/v1/auth/logout",
            headers={
                "Origin": ORIGIN,
                "X-CSRF-Token": response.json()["csrf_token"],
            },
        )


def test_password_change_revokes_all_sessions(client):
    register(client)
    signed_in = login(client)
    response = client.post(
        "/api/v1/auth/password",
        json={
            "current_password": "demo-student-password-12",
            "new_password": "updated-student-password-42",
        },
        headers={"Origin": ORIGIN, "X-CSRF-Token": signed_in.json()["csrf_token"]},
    )

    assert response.status_code == 204
    assert client.get("/api/v1/auth/session").status_code == 401
    assert login(client).status_code == 401
    assert login(client, password="updated-student-password-42").status_code == 200
    with client.app.state.session_factory() as db:
        assert db.scalar(
            select(SessionRecord).where(SessionRecord.revoked_at.is_(None))
        ) is not None


def test_request_body_limit_returns_413(client):
    response = client.post(
        "/api/v1/auth/login",
        content=b"x" * (64 * 1024 + 1),
        headers={
            "Origin": ORIGIN,
            "Content-Type": "application/json",
            "Content-Length": str(64 * 1024 + 1),
        },
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"


def test_cli_hashing_uses_argon2id():
    encoded = hash_password("example-long-password")
    assert encoded.startswith("$argon2")
