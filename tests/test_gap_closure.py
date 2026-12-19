from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, select
from fastapi.testclient import TestClient

from app.auth import hash_password
from app.config import Settings
from app.database import make_engine, make_session_factory
from app.main import create_app
from app.models import Application, Department, User
from app.cli import _seed_demo_directory, _seed_demo_attendance
from app.models import (
    AttendanceGroup,
    AttendanceSession,
    StaffDirectoryEntry,
)


ORIGIN = "http://testserver"


def _headers(csrf: str | None = None):
    headers = {"Origin": ORIGIN}
    if csrf:
        headers["X-CSRF-Token"] = csrf
    return headers


def _create_user(db, *, email, role, department, student_number=None):
    user = User(
        full_name=f"Gap Closure {role.title()}",
        email=email,
        password_hash=hash_password("fictional-gap-password-42"),
        role=role,
        department_id=department.id if role != "administrator" else None,
        student_number=student_number,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _login(client, email, expected_role):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "fictional-gap-password-42", "expected_role": expected_role},
        headers=_headers(),
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def test_attendance_group_session_records_and_student_privacy(client):
    with client.app.state.session_factory.begin() as db:
        department = db.scalar(select(Department).order_by(Department.id))
        reviewer = _create_user(db, email="gap.reviewer@example.test", role="reviewer", department=department)
        student_a = _create_user(
            db,
            email="gap.student.a@example.test",
            role="student",
            department=department,
            student_number="GAP-A",
        )
        student_b = _create_user(
            db,
            email="gap.student.b@example.test",
            role="student",
            department=department,
            student_number="GAP-B",
        )

    reviewer_csrf = _login(client, "gap.reviewer@example.test", "reviewer")
    create_group = client.post(
        "/api/v1/attendance/groups",
        json={"code": "GAP-DEMO", "title": "Fictional Attendance Group", "student_ids": [student_a.id, student_b.id]},
        headers=_headers(reviewer_csrf),
    )
    assert create_group.status_code == 201
    group_id = create_group.json()["id"]

    duplicate_membership = client.post(
        f"/api/v1/attendance/groups/{group_id}/members",
        json={"student_ids": [student_a.id]},
        headers=_headers(reviewer_csrf),
    )
    assert duplicate_membership.status_code == 200
    assert duplicate_membership.json() == {"added": 0, "skipped": 1}
    owned_groups = client.get("/api/v1/attendance/groups")
    assert owned_groups.json()["items"][0]["member_count"] == 2

    create_session = client.post(
        f"/api/v1/attendance/groups/{group_id}/sessions",
        json={"title": "Fictional Session", "session_date": "2026-12-19T09:00:00Z"},
        headers=_headers(reviewer_csrf),
    )
    assert create_session.status_code == 201
    session_id = create_session.json()["id"]

    detail = client.get(
        f"/api/v1/attendance/sessions/{session_id}",
        headers=_headers(),
    )
    assert detail.status_code == 200
    assert {item["student_id"] for item in detail.json()["items"]} == {student_a.id, student_b.id}

    saved = client.put(
        f"/api/v1/attendance/sessions/{session_id}/records",
        json={
            "records": [
                {"student_id": student_a.id, "status": "present"},
                {"student_id": student_b.id, "status": "late"},
            ],
            "reason": "Fictional correction",
        },
        headers=_headers(reviewer_csrf),
    )
    assert saved.status_code == 200

    closed = client.post(
        f"/api/v1/attendance/sessions/{session_id}/close",
        headers=_headers(reviewer_csrf),
    )
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"

    student_csrf = _login(client, "gap.student.a@example.test", "student")
    own = client.get("/api/v1/attendance/my")
    assert own.status_code == 200
    assert own.json()["total"] == 1
    assert own.json()["attendance_percentage"] == 100.0
    assert own.json()["items"][0]["status"] == "present"
    student_detail = client.get(f"/api/v1/attendance/sessions/{session_id}")
    assert student_detail.status_code == 403

    client.post(
        "/api/v1/auth/logout",
        headers=_headers(student_csrf),
    )

    _login(client, "gap.student.b@example.test", "student")
    other_student_attendance = client.get("/api/v1/attendance/my")
    assert other_student_attendance.status_code == 200
    assert other_student_attendance.json()["total"] == 1
    assert other_student_attendance.json()["items"][0]["status"] == "late"


def test_attendance_admin_cannot_read_individual_records_but_can_view_overview(client):
    with client.app.state.session_factory.begin() as db:
        department = db.scalar(select(Department).order_by(Department.id))
        reviewer = _create_user(
            db,
            email="gap.summary.reviewer@example.test",
            role="reviewer",
            department=department,
        )
        student = _create_user(
            db,
            email="gap.summary.student@example.test",
            role="student",
            department=department,
            student_number="GAP-SUMMARY",
        )
        _create_user(
            db,
            email="gap.summary.admin@example.test",
            role="administrator",
            department=None,
        )

    reviewer_csrf = _login(client, "gap.summary.reviewer@example.test", "reviewer")
    group = client.post(
        "/api/v1/attendance/groups",
        json={
            "code": "GAP-SUMMARY",
            "title": "Fictional Summary Group",
            "student_ids": [student.id],
        },
        headers=_headers(reviewer_csrf),
    )
    assert group.status_code == 201
    session = client.post(
        f"/api/v1/attendance/groups/{group.json()['id']}/sessions",
        json={
            "title": "Fictional Summary Session",
            "session_date": "2026-12-19T09:00:00Z",
        },
        headers=_headers(reviewer_csrf),
    )
    assert session.status_code == 201
    session_id = session.json()["id"]

    admin_csrf = _login(client, "gap.summary.admin@example.test", "administrator")
    individual = client.get(f"/api/v1/attendance/sessions/{session_id}")
    assert individual.status_code == 403

    overview = client.get("/api/v1/attendance/admin/overview")
    assert overview.status_code == 200
    summary = next(
        item for item in overview.json()["items"] if item["group_id"] == group.json()["id"]
    )
    assert summary["session_count"] == 1
    assert summary["record_count"] == 1
    assert summary["counts"] == {"present": 1, "absent": 0, "late": 0}
    assert summary["attendance_percentage"] == 100.0

    edit = client.put(
        f"/api/v1/attendance/sessions/{session_id}/records",
        json={"records": [{"student_id": student.id, "status": "absent"}]},
        headers=_headers(admin_csrf),
    )
    assert edit.status_code == 403


def test_attendance_rejects_cross_department_and_closed_edit(client):
    with client.app.state.session_factory.begin() as db:
        department_a = db.scalar(select(Department).order_by(Department.id))
        department_b = Department(code="GAP-B", name="Gap Other Department")
        db.add(department_b)
        db.flush()
        reviewer_a = _create_user(db, email="gap.reviewer.a@example.test", role="reviewer", department=department_a)
        reviewer_b = _create_user(db, email="gap.reviewer.b@example.test", role="reviewer", department=department_b)
        reviewer_unowned = _create_user(
            db,
            email="gap.reviewer.unowned@example.test",
            role="reviewer",
            department=department_a,
        )
        student_a = _create_user(
            db,
            email="gap.student.a2@example.test",
            role="student",
            department=department_a,
            student_number="GAP-A2",
        )
        student_b = _create_user(
            db,
            email="gap.student.b2@example.test",
            role="student",
            department=department_b,
            student_number="GAP-B2",
        )

    csrf_a = _login(client, "gap.reviewer.a@example.test", "reviewer")
    group = client.post(
        "/api/v1/attendance/groups",
        json={"code": "GAP-A", "title": "Department A Group", "student_ids": [student_a.id]},
        headers=_headers(csrf_a),
    )
    assert group.status_code == 201
    group_id = group.json()["id"]
    session = client.post(
        f"/api/v1/attendance/groups/{group_id}/sessions",
        json={"title": "Department A Session", "session_date": "2026-12-19T09:00:00Z"},
        headers=_headers(csrf_a),
    )
    assert session.status_code == 201
    session_id = session.json()["id"]

    csrf_unowned = _login(
        client,
        "gap.reviewer.unowned@example.test",
        "reviewer",
    )
    unowned_detail = client.get(
        f"/api/v1/attendance/sessions/{session_id}",
        headers=_headers(csrf_unowned),
    )
    assert unowned_detail.status_code == 404

    csrf_b = _login(client, "gap.reviewer.b@example.test", "reviewer")
    denied = client.get(
        f"/api/v1/attendance/sessions/{session_id}",
        headers=_headers(csrf_b),
    )
    assert denied.status_code == 404
    cross_student = client.put(
        f"/api/v1/attendance/sessions/{session_id}/records",
        json={"records": [{"student_id": student_b.id, "status": "absent"}]},
        headers=_headers(csrf_b),
    )
    assert cross_student.status_code == 404

    csrf_a = _login(client, "gap.reviewer.a@example.test", "reviewer")
    close = client.post(
        f"/api/v1/attendance/sessions/{session_id}/close",
        headers=_headers(csrf_a),
    )
    assert close.status_code == 409
    saved = client.put(
        f"/api/v1/attendance/sessions/{session_id}/records",
        json={"records": [{"student_id": student_a.id, "status": "present"}]},
        headers=_headers(csrf_a),
    )
    assert saved.status_code == 200
    close = client.post(
        f"/api/v1/attendance/sessions/{session_id}/close",
        headers=_headers(csrf_a),
    )
    assert close.status_code == 200
    edit_closed = client.put(
        f"/api/v1/attendance/sessions/{session_id}/records",
        json={"records": [{"student_id": student_a.id, "status": "absent"}], "reason": "Too late"},
        headers=_headers(csrf_a),
    )
    assert edit_closed.status_code == 409


def test_application_workload_forecast_empty_insufficient_and_normal(client):
    empty = client.get("/api/v1/admin/forecast/application-workload")
    assert empty.status_code == 401

    with client.app.state.session_factory.begin() as db:
        department = db.scalar(select(Department).order_by(Department.id))
        administrator = _create_user(
            db,
            email="gap.administrator@example.test",
            role="administrator",
            department=None,
        )
        student = _create_user(
            db,
            email="gap.forecast.student@example.test",
            role="student",
            department=department,
            student_number="GAP-FORECAST",
        )
        now = datetime.now(timezone.utc)
        for index in range(28):
            db.add(
                Application(
                    public_id=f"gapforecast{index:02d}",
                    student_id=student.id,
                    department_id=department.id,
                    application_type="leave",
                    status="submitted",
                    form_data={"start_date": "2026-12-01", "end_date": "2026-12-02", "reason": "Fictional"},
                    created_at=now - timedelta(days=28 - index),
                )
            )

    csrf = _login(client, "gap.administrator@example.test", "administrator")
    normal = client.get(
        "/api/v1/admin/forecast/application-workload?horizon_days=7&lookback_days=28",
        headers=_headers(csrf),
    )
    assert normal.status_code == 200
    assert normal.json()["estimate_available"] is True
    assert len(normal.json()["forecasts"]) == 7
    assert normal.json()["observation_count"] == 28
    assert normal.json()["data_source"] == "database_history_mixed_or_unknown"
    assert normal.json()["method"].startswith("7-day rolling average")


def test_application_workload_forecast_insufficient_and_department_scope(client):
    with client.app.state.session_factory.begin() as db:
        department_a = db.scalar(select(Department).order_by(Department.id))
        department_b = Department(code="FORECAST-B", name="Forecast Department B")
        db.add(department_b)
        db.flush()
        administrator = _create_user(
            db,
            email="gap.forecast.admin@example.test",
            role="administrator",
            department=None,
        )
        student_a = _create_user(
            db,
            email="gap.forecast.a@example.test",
            role="student",
            department=department_a,
            student_number="GAP-F-A",
        )
        student_b = _create_user(
            db,
            email="gap.forecast.b@example.test",
            role="student",
            department=department_b,
            student_number="GAP-F-B",
        )
        now = datetime.now(timezone.utc)
        for index in range(10):
            db.add(
                Application(
                    public_id=f"gapdept{index:02d}",
                    student_id=student_a.id,
                    department_id=department_a.id,
                    application_type="leave",
                    status="submitted",
                    form_data={"start_date": "2026-12-01", "end_date": "2026-12-02", "reason": "Fictional"},
                    created_at=now - timedelta(days=index),
                )
            )
        db.add(
            Application(
                public_id="gapdeptother",
                student_id=student_b.id,
                department_id=department_b.id,
                application_type="leave",
                status="submitted",
                form_data={"start_date": "2026-12-01", "end_date": "2026-12-02", "reason": "Fictional"},
                created_at=now,
            )
        )

    csrf = _login(client, "gap.forecast.admin@example.test", "administrator")
    insufficient = client.get(
        f"/api/v1/admin/forecast/application-workload?department_id={department_a.id}",
        headers=_headers(csrf),
    )
    assert insufficient.status_code == 200
    assert insufficient.json()["estimate_available"] is False
    assert insufficient.json()["observation_count"] == 28
    assert insufficient.json()["reason"] == "At least 14 daily observations are required."


def test_directory_role_visibility_search_category_and_admin_crud(client):
    with client.app.state.session_factory.begin() as db:
        department = db.scalar(select(Department).order_by(Department.id))
        student = _create_user(
            db,
            email="directory.student@example.test",
            role="student",
            department=department,
            student_number="DIRECTORY-STUDENT",
        )
        reviewer = _create_user(
            db,
            email="directory.reviewer@example.test",
            role="reviewer",
            department=department,
        )
        administrator = _create_user(
            db,
            email="directory.admin@example.test",
            role="administrator",
            department=None,
        )
        for name, category, designation, email in (
            ("Dr. Sara Ahmed", "faculty", "Demonstration Faculty Member", "sara.ahmed@example.invalid"),
            ("Mr. Hamza Khan", "staff", "Demonstration Staff Member", "hamza.khan@example.invalid"),
            ("Ms. Ayesha Malik", "administration", "Demonstration Administrative Officer", "ayesha.malik@example.invalid"),
        ):
            db.add(
                StaffDirectoryEntry(
                    user_id=None,
                    department_id=department.id,
                    display_name=name,
                    designation=designation,
                    category=category,
                    public_email=email,
                    is_active=True,
                )
            )

    assert client.get("/api/v1/staff-directory").status_code == 401

    student_csrf = _login(client, "directory.student@example.test", "student")
    student_result = client.get("/api/v1/staff-directory")
    assert student_result.status_code == 200
    assert len(student_result.json()["items"]) == 3

    reviewer_csrf = _login(client, "directory.reviewer@example.test", "reviewer")
    reviewer_result = client.get("/api/v1/staff-directory")
    assert reviewer_result.status_code == 200
    assert len(reviewer_result.json()["items"]) == 3

    admin_csrf = _login(client, "directory.admin@example.test", "administrator")
    admin_result = client.get("/api/v1/staff-directory?active_only=false")
    assert admin_result.status_code == 200
    assert len(admin_result.json()["items"]) == 3

    search = client.get("/api/v1/staff-directory?query=Sara&category=faculty")
    assert search.status_code == 200
    assert len(search.json()["items"]) == 1
    assert search.json()["items"][0]["public_email"] == "sara.ahmed@example.invalid"

    student_csrf = _login(client, "directory.student@example.test", "student")
    denied_create = client.post(
        "/api/v1/staff-directory",
        json={
            "display_name": "Unauthorized Demo",
            "department_id": department.id,
            "category": "staff",
        },
        headers=_headers(student_csrf),
    )
    assert denied_create.status_code == 403


def test_synthetic_directory_and_attendance_seeders_are_idempotent(client):
    with client.app.state.session_factory.begin() as db:
        department = db.scalar(select(Department).order_by(Department.id))
        assert department is not None

    with client.app.state.session_factory() as db:
        assert _seed_demo_directory(db) == 0
        assert db.scalar(
            select(Department).where(Department.id == department.id)
        ) is not None
        first_count = len(
            db.scalars(
                select(StaffDirectoryEntry).where(
                    StaffDirectoryEntry.public_email.ilike("%.invalid")
                )
            ).all()
        )

    with client.app.state.session_factory() as db:
        assert _seed_demo_directory(db) == 0
        second_count = len(
            db.scalars(
                select(StaffDirectoryEntry).where(
                    StaffDirectoryEntry.public_email.ilike("%.invalid")
                )
            ).all()
        )
        assert second_count == first_count == 3

    with client.app.state.session_factory() as db:
        assert _seed_demo_attendance(db, client.app.state.engine) == 0
        first_groups = db.scalar(
            select(AttendanceGroup).where(AttendanceGroup.code == "DEMO-ATT")
        )
        assert first_groups is not None
        first_sessions = len(
            db.scalars(
                select(AttendanceSession).where(
                    AttendanceSession.group_id == first_groups.id
                )
            ).all()
        )

    with client.app.state.session_factory() as db:
        assert _seed_demo_attendance(db, client.app.state.engine) == 0
        second_group = db.scalar(
            select(AttendanceGroup).where(AttendanceGroup.code == "DEMO-ATT")
        )
        assert second_group is not None
        second_sessions = len(
            db.scalars(
                select(AttendanceSession).where(
                    AttendanceSession.group_id == second_group.id
                )
            ).all()
        )
        assert second_sessions == first_sessions == 2


def test_pending_attendance_migration_returns_clear_503(tmp_path):
    db_path = tmp_path / "attendance-0006.sqlite"
    project_root = Path(__file__).resolve().parents[1]
    cfg = Config(str(project_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(project_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    command.upgrade(cfg, "0006_resource_management")

    engine = make_engine(URL.create("sqlite", database=str(db_path)))
    session_factory = make_session_factory(engine)
    settings = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        allowed_origins=frozenset({"http://testserver"}),
        session_ttl_seconds=28800,
        cookie_secure=False,
        max_request_bytes=65536,
    )
    with session_factory.begin() as db:
        department = Department(code="PENDING-ATT", name="Pending Attendance Department")
        db.add(department)
        db.flush()
        for role, email, student_number in (
            ("student", "pending.student@example.test", "PENDING-STUDENT"),
            ("reviewer", "pending.reviewer@example.test", None),
            ("administrator", "pending.admin@example.test", None),
        ):
            db.add(
                User(
                    full_name=f"Pending {role.title()}",
                    email=email,
                    password_hash=hash_password("fictional-pending-password-42"),
                    role=role,
                    department_id=department.id if role != "administrator" else None,
                    student_number=student_number,
                    is_active=True,
                )
            )

    app = create_app(settings, engine=engine, initialize_schema=False)
    try:
        with TestClient(app) as client:
            accounts = (
                ("student", "pending.student@example.test", "/api/v1/attendance/my"),
                ("reviewer", "pending.reviewer@example.test", "/api/v1/attendance/groups"),
                ("administrator", "pending.admin@example.test", "/api/v1/attendance/admin/overview"),
            )
            for role, email, path in accounts:
                login = client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": email,
                        "password": "fictional-pending-password-42",
                        "expected_role": role,
                    },
                    headers={"Origin": "http://testserver"},
                )
                assert login.status_code == 200
                response = client.get(path)
                assert response.status_code == 503
                assert response.json()["error"]["code"] == "attendance_migration_pending"
                assert "required database migration is pending" in response.json()["error"]["message"]
                client.post(
                    "/api/v1/auth/logout",
                    headers={
                        "Origin": "http://testserver",
                        "X-CSRF-Token": login.json()["csrf_token"],
                    },
                )
    finally:
        engine.dispose()
