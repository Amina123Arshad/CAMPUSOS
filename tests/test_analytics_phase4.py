from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy import event

from app.auth import hash_password
from app.models import (
    Application,
    ApplicationStatusHistory,
    AuditEvent,
    CampusResource,
    Department,
    ResourceBooking,
    ResourceMaintenance,
    User,
)
from app.services.analytics_service import (
    calculate_application_analytics,
    calculate_resource_analytics,
    generate_application_csv,
    csv_formula_safe,
    parse_analytics_range,
)
from app.services.resource_service import list_maintenance

ORIGIN = "http://testserver"
UTC = timezone.utc
KARACHI = ZoneInfo("Asia/Karachi")


def create_user(db, *, email, role, department_id=None):
    user = User(
        full_name=f"Fictional {role.title()}",
        email=email,
        password_hash=hash_password("fictional-phase4-password-1"),
        role=role,
        department_id=department_id,
        student_number="P4-STUDENT" if role == "student" else None,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def login(client, email):
    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": ORIGIN},
        json={
            "email": email,
            "password": "fictional-phase4-password-1",
        },
    )
    assert response.status_code == 200
    return response.json()["csrf_token"]


def test_application_processing_and_backlog_boundaries(client):
    with client.app.state.session_factory.begin() as db:
        department = Department(code="P4A", name="Phase 4 Department A")
        db.add(department)
        db.flush()
        student = create_user(
            db,
            email="phase4.student@example.test",
            role="student",
            department_id=department.id,
        )
        administrator = create_user(
            db,
            email="phase4.admin@example.test",
            role="administrator",
        )
        submitted = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
        approved = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)

        completed = Application(
            public_id="p4completed",
            student_id=student.id,
            department_id=department.id,
            application_type="character_certificate",
            status="approved",
            form_data={"purpose": "Fictional analytics purpose"},
            created_at=submitted,
            updated_at=approved,
        )
        db.add(completed)
        db.flush()
        db.add_all(
            [
                ApplicationStatusHistory(
                    application_id=completed.id,
                    actor_user_id=student.id,
                    event_type="submitted",
                    from_status=None,
                    to_status="submitted",
                    created_at=submitted,
                ),
                ApplicationStatusHistory(
                    application_id=completed.id,
                    actor_user_id=administrator.id,
                    event_type="approved",
                    from_status="under_review",
                    to_status="approved",
                    created_at=approved,
                ),
            ]
        )

        pending = Application(
            public_id="p4pending",
            student_id=student.id,
            department_id=department.id,
            application_type="leave",
            status="information_requested",
            form_data={"reason": "Fictional leave"},
            created_at=datetime(2026, 11, 20, 9, 0, tzinfo=UTC),
            updated_at=datetime(2026, 11, 20, 9, 0, tzinfo=UTC),
        )
        db.add(pending)
        db.flush()
        db.add(
            ApplicationStatusHistory(
                application_id=pending.id,
                actor_user_id=student.id,
                event_type="submitted",
                from_status=None,
                to_status="submitted",
                created_at=pending.created_at,
            )
        )

    with client.app.state.session_factory() as db:
        metrics = calculate_application_analytics(
            db,
            start_date=datetime(2026, 11, 1).date(),
            end_date=datetime(2026, 12, 31).date(),
        )

    assert metrics["total_applications"] == 2
    assert metrics["status_counts"]["approved"] == 1
    assert metrics["status_counts"]["information_requested"] == 1
    assert metrics["status_counts"]["cancelled"] == 0
    assert metrics["processing_time"]["count"] == 1
    assert metrics["processing_time"]["average_hours"] == 48.0
    assert metrics["processing_time"]["median_hours"] == 48.0
    assert metrics["backlog"]["awaiting_student_information"] == 1
    assert metrics["backlog"]["aging"]["over_14_days"] >= 1


def test_analytics_authorization_department_isolation_and_csv(client):
    with client.app.state.session_factory.begin() as db:
        department_a = Department(code="P4A2", name="=Department A")
        department_b = Department(code="P4B2", name="Department B")
        db.add_all([department_a, department_b])
        db.flush()
        student = create_user(
            db,
            email="phase4.student2@example.test",
            role="student",
            department_id=department_a.id,
        )
        student.student_number = "P4-STUDENT-2"
        reviewer = create_user(
            db,
            email="phase4.reviewer@example.test",
            role="reviewer",
            department_id=department_a.id,
        )
        administrator = create_user(
            db,
            email="phase4.admin2@example.test",
            role="administrator",
        )
        application = Application(
            public_id="=FORMULA-P4",
            student_id=student.id,
            department_id=department_a.id,
            application_type="leave",
            status="submitted",
            form_data={"reason": "Fictional"},
            created_at=datetime(2026, 12, 18, 9, 0, tzinfo=UTC),
        )
        db.add(application)

    assert client.get("/api/v1/admin/analytics/overview").status_code == 401

    student_csrf = login(client, "phase4.student2@example.test")
    assert client.get("/api/v1/admin/analytics/overview").status_code == 403
    assert client.get("/api/v1/reviewer/analytics/overview").status_code == 403

    reviewer_csrf = login(client, "phase4.reviewer@example.test")
    reviewer_result = client.get("/api/v1/reviewer/analytics/overview")
    assert reviewer_result.status_code == 200
    assert reviewer_result.json()["total_applications"] == 1
    reviewer_csv = client.get("/api/v1/reviewer/reports/applications.csv")
    assert reviewer_csv.status_code == 200
    assert "P4-STUDENT-2" not in reviewer_csv.text

    admin_csrf = login(client, "phase4.admin2@example.test")
    admin_result = client.get(
        "/api/v1/admin/analytics/overview",
        headers={"Origin": ORIGIN},
    )
    assert admin_result.status_code == 200
    assert admin_result.json()["total_applications"] == 1
    assert client.get(
        "/api/v1/admin/analytics/overview?start=bad-date"
    ).status_code == 422
    assert client.get(
        "/api/v1/admin/analytics/overview?start=2025-01-01&end=2026-12-31"
    ).status_code == 422

    cross_department = client.get(
        "/api/v1/admin/analytics/overview?department_id="
        f"{department_b_id if (department_b_id := 999999) else 999999}"
    )
    assert cross_department.status_code == 200
    assert cross_department.json()["total_applications"] == 0

    csv_result = client.get(
        "/api/v1/admin/reports/applications.csv"
    )
    assert csv_result.status_code == 200
    assert csv_result.headers["content-type"].startswith("text/csv")
    assert "public_id" in csv_result.text
    assert "'=FORMULA-P4" in csv_result.text
    assert "'=Department A" in csv_result.text


def test_resource_utilization_excludes_maintenance_and_merges_overlaps(client):
    with client.app.state.session_factory.begin() as db:
        department = Department(code="P4RES", name="Phase 4 Resources")
        db.add(department)
        db.flush()
        administrator = create_user(
            db,
            email="phase4.resource.admin@example.test",
            role="administrator",
        )
        student = create_user(
            db,
            email="phase4.resource.student@example.test",
            role="student",
            department_id=department.id,
        )
        resource = CampusResource(
            code="P4-HALL",
            name="Phase 4 Hall",
            resource_type="seminar_hall",
            department_id=department.id,
            capacity=100,
            facilities=[],
            opening_time="08:00",
            closing_time="20:00",
            is_active=True,
        )
        db.add(resource)
        db.flush()
        date = datetime(2026, 12, 18, tzinfo=UTC).date()
        db.add(
            ResourceMaintenance(
                resource_id=resource.id,
                start_at=datetime(2026, 12, 18, 11, 0, tzinfo=UTC),
                end_at=datetime(2026, 12, 18, 11, 30, tzinfo=UTC),
                reason="Fictional maintenance",
                created_by_user_id=administrator.id,
            )
        )
        db.add_all(
            [
                ResourceBooking(
                    public_id="p4book1",
                    resource_id=resource.id,
                    user_id=student.id,
                    start_at=datetime(2026, 12, 18, 10, 0, tzinfo=UTC),
                    end_at=datetime(2026, 12, 18, 12, 0, tzinfo=UTC),
                    purpose="Fictional overlap",
                    attendee_count=10,
                    status="approved",
                ),
                ResourceBooking(
                    public_id="p4book2",
                    resource_id=resource.id,
                    user_id=student.id,
                    start_at=datetime(2026, 12, 18, 11, 30, tzinfo=UTC),
                    end_at=datetime(2026, 12, 18, 13, 0, tzinfo=UTC),
                    purpose="Fictional overlap",
                    attendee_count=10,
                    status="approved",
                ),
            ]
        )

    with client.app.state.session_factory() as db:
        metrics = calculate_resource_analytics(
            db,
            start_date=date,
            end_date=date,
        )

    assert metrics["active_resources"] == 1
    assert metrics["booking_status_counts"]["approved"] == 2
    assert metrics["maintenance_period_count"] == 1
    assert metrics["maintenance_duration_hours"] == 0.5
    assert metrics["approved_booked_hours"] == 2.5
    assert metrics["available_operating_hours_excluding_maintenance"] == 11.5
    assert metrics["utilization_percent"] == 21.74


def test_date_range_validation_and_formula_escape():
    start, end = parse_analytics_range("2026-12-01", "2026-12-18")
    assert (start, end) == (
        datetime(2026, 12, 1).date(),
        datetime(2026, 12, 18).date(),
    )
    assert csv_formula_safe("=SUM(A1:A2)") == "'=SUM(A1:A2)"
    assert csv_formula_safe("+123") == "'+123"
    assert csv_formula_safe("normal value") == "normal value"
    with pytest.raises(Exception):
        parse_analytics_range("2025-01-01", "2026-12-31")


def test_reopened_application_without_terminal_status_has_no_processing_duration(client):
    with client.app.state.session_factory.begin() as db:
        department = Department(code="P4R", name="Phase 4 Reopen")
        db.add(department)
        db.flush()
        student = create_user(
            db,
            email="phase4.reopen.student@example.test",
            role="student",
            department_id=department.id,
        )
        administrator = create_user(
            db,
            email="phase4.reopen.admin@example.test",
            role="administrator",
        )
        application = Application(
            public_id="p4-reopened",
            student_id=student.id,
            department_id=department.id,
            application_type="leave",
            status="under_review",
            form_data={"reason": "Fictional reopen"},
            created_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        )
        db.add(application)
        db.flush()
        db.add_all(
            [
                ApplicationStatusHistory(
                    application_id=application.id,
                    actor_user_id=student.id,
                    event_type="submitted",
                    from_status=None,
                    to_status="submitted",
                    created_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
                ),
                ApplicationStatusHistory(
                    application_id=application.id,
                    actor_user_id=administrator.id,
                    event_type="approved",
                    from_status="under_review",
                    to_status="approved",
                    created_at=datetime(2026, 12, 2, 9, 0, tzinfo=UTC),
                ),
                ApplicationStatusHistory(
                    application_id=application.id,
                    actor_user_id=administrator.id,
                    event_type="review_resumed",
                    from_status="approved",
                    to_status="under_review",
                    created_at=datetime(2026, 12, 3, 9, 0, tzinfo=UTC),
                ),
            ]
        )

    with client.app.state.session_factory() as db:
        metrics = calculate_application_analytics(
            db,
            start_date=datetime(2026, 12, 1).date(),
            end_date=datetime(2026, 12, 31).date(),
        )
    assert metrics["processing_time"]["count"] == 0
    assert metrics["processing_time"]["median_hours"] is None


def test_maintenance_history_uses_bulk_affected_booking_queries(client):
    with client.app.state.session_factory.begin() as db:
        department = Department(code="P5QUERY", name="Phase 5 Query")
        db.add(department)
        db.flush()
        administrator = create_user(
            db,
            email="phase5.query.admin@example.test",
            role="administrator",
        )
        student = create_user(
            db,
            email="phase5.query.student@example.test",
            role="student",
            department_id=department.id,
        )
        resource = CampusResource(
            code="P5-Q",
            name="Phase 5 Query Hall",
            resource_type="meeting_room",
            department_id=department.id,
            capacity=20,
            facilities=[],
            opening_time="08:00",
            closing_time="20:00",
            is_active=True,
        )
        db.add(resource)
        db.flush()
        for index in range(3):
            db.add(
                ResourceMaintenance(
                    resource_id=resource.id,
                    start_at=datetime(2026, 12, 1 + index, 10, 0, tzinfo=UTC),
                    end_at=datetime(2026, 12, 1 + index, 11, 0, tzinfo=UTC),
                    reason="Fictional query maintenance",
                    created_by_user_id=administrator.id,
                )
            )

    engine = client.app.state.engine
    statements = []

    def before_cursor_execute(
        _connection,
        _cursor,
        statement,
        _parameters,
        _context,
        _executemany,
    ):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    try:
        with client.app.state.session_factory() as db:
            periods, total = list_maintenance(
                db,
                resource_id=None,
                page=1,
                page_size=100,
            )
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)

    assert total == 3
    assert len(periods) == 3
    assert len(statements) <= 3


def test_audit_analytics_is_admin_only_and_excludes_sensitive_payload(client):
    with client.app.state.session_factory.begin() as db:
        administrator = create_user(
            db,
            email="phase4.audit.admin@example.test",
            role="administrator",
        )
        db.add(
            AuditEvent(
                actor_user_id=administrator.id,
                event_type="application_approved",
                entity_type="application",
                entity_id="p4-audit-app",
                outcome="success",
                metadata_json={
                    "password": "must-not-be-returned",
                    "token": "must-not-be-returned",
                },
            )
        )

    assert client.get("/api/v1/admin/analytics/audit").status_code == 401
    login(client, "phase4.audit.admin@example.test")
    response = client.get("/api/v1/admin/analytics/audit")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total_events"] == 1
    assert payload["event_counts"]["application_approved"] == 1
    assert "password" not in str(payload)
    assert "token" not in str(payload)
