from __future__ import annotations

import pytest
from sqlalchemy import select

from app.auth import hash_password
from app.models import AuditEvent, Department, Notification, User
from app.services.audit_service import record_audit_event, sanitize_audit_metadata
from app.services.notification_service import create_notification, validate_internal_link

ORIGIN = "http://testserver"


def register_student(client, email, student_number, department_id):
    return client.post(
        "/api/v1/auth/register",
        headers={"Origin": ORIGIN},
        json={
            "full_name": "Fictional Student",
            "email": email,
            "password": "fictional-student-password-1",
            "student_number": student_number,
            "department_id": department_id,
        },
    )


def create_privileged(client, role, email, department_id=None, full_name=None):
    with client.app.state.session_factory() as db:
        user = User(
            full_name=full_name or f"Fictional {role.title()}",
            email=email,
            password_hash=hash_password("fictional-staff-password-1"),
            role=role,
            department_id=department_id if role == "reviewer" else None,
            student_number=None,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id


def login(client, email, password="fictional-staff-password-1"):
    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": ORIGIN},
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return response.json()["csrf_token"]


def write_headers(csrf):
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


def test_notification_routing_across_workflow_and_persistence(client):
    departments = client.get("/api/v1/departments").json()["items"]
    dept1_id = departments[0]["id"]
    dept2_id = departments[1]["id"]

    create_privileged(client, "reviewer", "rev1@example.test", dept1_id)
    create_privileged(client, "reviewer", "rev2@example.test", dept2_id)
    create_privileged(client, "administrator", "admin@example.test")

    assert register_student(client, "stud1@example.test", "N-1001", dept1_id).status_code == 201
    student_csrf = login(client, "stud1@example.test", "fictional-student-password-1")

    # 1. Student submits character certificate application
    created = client.post(
        "/api/v1/applications",
        headers=write_headers(student_csrf),
        json={
            "application_type": "character_certificate",
            "form_data": {"purpose": "Graduate fellowship"},
        },
    )
    assert created.status_code == 201
    public_id = created.json()["public_id"]

    # Student sees submission confirmation
    student_inbox = client.get("/api/v1/notifications").json()
    assert student_inbox["total"] == 1
    assert student_inbox["unread_count"] == 1
    assert student_inbox["items"][0]["notification_type"] == "application_submitted"
    assert student_inbox["items"][0]["internal_link"] == f"/applications/{public_id}"
    assert student_inbox["items"][0]["is_read"] is False

    # Logout + login: notification persists
    client.post("/api/v1/auth/logout", headers=write_headers(student_csrf))
    student_csrf = login(client, "stud1@example.test", "fictional-student-password-1")
    assert client.get("/api/v1/notifications/unread-count").json()["unread_count"] == 1

    # Department 2 reviewer must NOT receive department 1's notification
    login(client, "rev2@example.test")
    assert client.get("/api/v1/notifications").json()["total"] == 0

    # Admin must NOT receive routine submission notification when department has active reviewers
    login(client, "admin@example.test")
    assert client.get("/api/v1/notifications").json()["total"] == 0

    # Department 1 reviewer receives new application notification
    rev1_csrf = login(client, "rev1@example.test")
    rev1_inbox = client.get("/api/v1/notifications").json()
    assert rev1_inbox["total"] == 1
    assert rev1_inbox["items"][0]["notification_type"] == "application_submitted"

    # 2. Reviewer starts review -> student notified; reviewer & admin not notified
    assert (
        client.post(
            f"/api/v1/reviewer/applications/{public_id}/start",
            headers=write_headers(rev1_csrf),
            json={"remarks": "Checking documents"},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/notifications").json()["total"] == 1

    # 3. Reviewer adds plain note -> student notified; admin still not notified
    assert (
        client.post(
            f"/api/v1/reviewer/applications/{public_id}/review",
            headers=write_headers(rev1_csrf),
            json={"remarks": "Initial check complete"},
        ).status_code
        == 201
    )
    login(client, "admin@example.test")
    assert client.get("/api/v1/notifications").json()["total"] == 0

    # 4. Reviewer adds recommendation -> student notified AND admin notified
    rev1_csrf = login(client, "rev1@example.test")
    assert (
        client.post(
            f"/api/v1/reviewer/applications/{public_id}/review",
            headers=write_headers(rev1_csrf),
            json={"remarks": "Verified", "recommendation": "recommend_approval"},
        ).status_code
        == 201
    )

    login(client, "stud1@example.test", "fictional-student-password-1")
    student_types = [
        item["notification_type"]
        for item in client.get("/api/v1/notifications").json()["items"]
    ]
    assert student_types == [
        "application_recommendation",
        "application_review_note",
        "application_review_started",
        "application_submitted",
    ]

    admin_csrf = login(client, "admin@example.test")
    admin_inbox = client.get("/api/v1/notifications").json()
    assert admin_inbox["total"] == 1
    assert admin_inbox["items"][0]["notification_type"] == "application_ready_for_decision"

    # 5. Admin approves character certificate -> student gets approval + certificate_available, reviewer gets update
    assert (
        client.post(
            f"/api/v1/admin/applications/{public_id}/decision",
            headers=write_headers(admin_csrf),
            json={"decision": "approve"},
        ).status_code
        == 200
    )

    login(client, "stud1@example.test", "fictional-student-password-1")
    student_after = client.get("/api/v1/notifications").json()
    assert student_after["total"] == 6
    assert student_after["unread_count"] == 6
    assert student_after["items"][0]["notification_type"] == "certificate_available"
    assert student_after["items"][1]["notification_type"] == "application_approved"

    login(client, "rev1@example.test")
    rev1_after = client.get("/api/v1/notifications").json()
    assert rev1_after["total"] == 2
    assert rev1_after["items"][0]["notification_type"] == "application_decision_update"


def test_unstaffed_department_submission_notifies_administrator(client):
    dept_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    create_privileged(client, "administrator", "admin@example.test")
    assert register_student(client, "lone@example.test", "N-1002", dept_id).status_code == 201
    csrf = login(client, "lone@example.test", "fictional-student-password-1")

    res = client.post(
        "/api/v1/applications",
        headers=write_headers(csrf),
        json={
            "application_type": "leave",
            "form_data": {
                "start_date": "2026-12-18",
                "end_date": "2026-12-19",
                "reason": "Family travel",
            },
        },
    )
    assert res.status_code == 201

    login(client, "admin@example.test")
    admin_inbox = client.get("/api/v1/notifications").json()
    assert admin_inbox["total"] == 1
    assert admin_inbox["items"][0]["notification_type"] == "application_attention_required"


def test_notification_read_controls_pagination_and_cross_user_isolation(client):
    dept_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    assert register_student(client, "alice@example.test", "N-2001", dept_id).status_code == 201
    assert register_student(client, "bob@example.test", "N-2002", dept_id).status_code == 201

    alice_csrf = login(client, "alice@example.test", "fictional-student-password-1")
    for idx in range(3):
        assert (
            client.post(
                "/api/v1/applications",
                headers=write_headers(alice_csrf),
                json={
                    "application_type": "document_request",
                    "form_data": {"document_type": f"Letter {idx}", "purpose": "Academic"},
                },
            ).status_code
            == 201
        )

    # Pagination & unread filtering
    page1 = client.get("/api/v1/notifications?page=1&page_size=2").json()
    page2 = client.get("/api/v1/notifications?page=2&page_size=2").json()
    assert page1["total"] == 3
    assert page1["unread_count"] == 3
    assert len(page1["items"]) == 2
    assert len(page2["items"]) == 1
    assert page1["items"][0]["id"] > page1["items"][1]["id"] > page2["items"][0]["id"]

    first_id = page1["items"][0]["id"]
    # Missing CSRF rejected
    assert (
        client.post(f"/api/v1/notifications/{first_id}/read", headers={"Origin": ORIGIN}).status_code
        == 403
    )

    # Bob cannot see or mark Alice's notification
    bob_csrf = login(client, "bob@example.test", "fictional-student-password-1")
    assert client.get("/api/v1/notifications").json()["total"] == 0
    cross_read = client.post(
        f"/api/v1/notifications/{first_id}/read",
        headers=write_headers(bob_csrf),
    )
    assert cross_read.status_code == 404

    # Alice marks one as read, then marks all as read
    alice_csrf = login(client, "alice@example.test", "fictional-student-password-1")
    marked_one = client.post(
        f"/api/v1/notifications/{first_id}/read",
        headers=write_headers(alice_csrf),
    )
    assert marked_one.status_code == 200
    assert marked_one.json()["notification"]["is_read"] is True
    assert marked_one.json()["notification"]["read_at"] is not None
    assert marked_one.json()["unread_count"] == 2

    unread_only = client.get("/api/v1/notifications?unread_only=true").json()
    assert unread_only["total"] == 2
    assert all(not item["is_read"] for item in unread_only["items"])

    marked_all = client.post(
        "/api/v1/notifications/read-all",
        headers=write_headers(alice_csrf),
    )
    assert marked_all.status_code == 200
    assert marked_all.json() == {"marked_read": 2, "unread_count": 0}
    assert client.get("/api/v1/notifications/unread-count").json()["unread_count"] == 0

    # Invalid pagination & unauthenticated access
    assert client.get("/api/v1/notifications?page=0").status_code == 422
    assert client.get("/api/v1/notifications?page_size=101").status_code == 422
    client.post("/api/v1/auth/logout", headers=write_headers(alice_csrf))
    assert client.get("/api/v1/notifications").status_code == 401
    assert client.get("/api/v1/notifications/unread-count").status_code == 401


def test_notification_deduplication_and_safe_links(client):
    dept_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    student_id = create_privileged(client, "reviewer", "dedupe.rev@example.test", dept_id)

    with client.app.state.session_factory.begin() as db:
        first = create_notification(
            db,
            recipient_user_id=student_id,
            notification_type="department_updated",
            title="Test",
            message="First",
            internal_link="/applications/abc123",
            dedupe_key="unique-event-key-1",
        )
        second = create_notification(
            db,
            recipient_user_id=student_id,
            notification_type="department_updated",
            title="Test",
            message="Duplicate",
            internal_link="/applications/abc123",
            dedupe_key="unique-event-key-1",
        )
        assert first is not None
        assert second is None

    with client.app.state.session_factory.begin() as db:
        third = create_notification(
            db,
            recipient_user_id=student_id,
            notification_type="department_updated",
            title="Test",
            message="Duplicate after commit",
            internal_link="/applications/abc123",
            dedupe_key="unique-event-key-1",
        )
        assert third is None

    for bad_link in (
        "javascript:alert(1)",
        "https://evil.example/phish",
        "//evil.example/phish",
        "/applications/123?redirect=http://evil",
    ):
        with pytest.raises(ValueError):
            validate_internal_link(bad_link)


def test_failed_operations_create_no_notifications_or_audit_events(client):
    dept_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    create_privileged(client, "reviewer", "rev.fail@example.test", dept_id)
    create_privileged(client, "administrator", "admin.fail@example.test")
    assert register_student(client, "stud.fail@example.test", "N-3001", dept_id).status_code == 201

    stud_csrf = login(client, "stud.fail@example.test", "fictional-student-password-1")
    # Invalid application payload
    assert (
        client.post(
            "/api/v1/applications",
            headers=write_headers(stud_csrf),
            json={"application_type": "character_certificate", "form_data": {"purpose": ""}},
        ).status_code
        == 422
    )
    with client.app.state.session_factory() as db:
        assert db.scalars(select(Notification)).all() == []
        assert db.scalars(select(AuditEvent)).all() == []

    # Valid submission
    created = client.post(
        "/api/v1/applications",
        headers=write_headers(stud_csrf),
        json={"application_type": "leave", "form_data": {"start_date": "2026-12-18", "end_date": "2026-12-19", "reason": "Test"}},
    )
    assert created.status_code == 201
    public_id = created.json()["public_id"]

    with client.app.state.session_factory() as db:
        baseline_notif_count = len(db.scalars(select(Notification)).all())
        baseline_audit_count = len(db.scalars(select(AuditEvent)).all())

    # Early review note fails with 409
    rev_csrf = login(client, "rev.fail@example.test")
    assert (
        client.post(
            f"/api/v1/reviewer/applications/{public_id}/review",
            headers=write_headers(rev_csrf),
            json={"remarks": "Too early"},
        ).status_code
        == 409
    )

    # Rejection without reason fails with 422
    admin_csrf = login(client, "admin.fail@example.test")
    assert (
        client.post(
            f"/api/v1/admin/applications/{public_id}/decision",
            headers=write_headers(admin_csrf),
            json={"decision": "reject"},
        ).status_code
        == 422
    )

    # Duplicate department creation fails with 409
    assert (
        client.post(
            "/api/v1/departments",
            headers=write_headers(admin_csrf),
            json={"code": "DEMO-COMP", "name": "Duplicate"},
        ).status_code
        == 409
    )

    with client.app.state.session_factory() as db:
        assert len(db.scalars(select(Notification)).all()) == baseline_notif_count
        assert len(db.scalars(select(AuditEvent)).all()) == baseline_audit_count


def test_audit_trail_sequence_authorization_filtering_and_immutability(client):
    dept_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    rev_id = create_privileged(client, "reviewer", "audit.rev@example.test", dept_id)
    admin_id = create_privileged(client, "administrator", "audit.admin@example.test")
    assert register_student(client, "audit.stud@example.test", "A-1001", dept_id).status_code == 201

    stud_csrf = login(client, "audit.stud@example.test", "fictional-student-password-1")
    created = client.post(
        "/api/v1/applications",
        headers=write_headers(stud_csrf),
        json={
            "application_type": "character_certificate",
            "form_data": {"purpose": "<script>alert('xss')</script>"},
        },
    )
    assert created.status_code == 201
    public_id = created.json()["public_id"]

    # Student cannot access audit history
    assert client.get("/api/v1/admin/audit-events").status_code == 403

    # Reviewer cannot access global audit history
    rev_csrf = login(client, "audit.rev@example.test")
    assert client.get("/api/v1/admin/audit-events").status_code == 403
    assert (
        client.post(
            f"/api/v1/reviewer/applications/{public_id}/start",
            headers=write_headers(rev_csrf),
            json={"remarks": "Sensitive internal note"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/reviewer/applications/{public_id}/review",
            headers=write_headers(rev_csrf),
            json={"remarks": "Private remarks", "recommendation": "recommend_approval"},
        ).status_code
        == 201
    )

    admin_csrf = login(client, "audit.admin@example.test")
    dept_res = client.post(
        "/api/v1/departments",
        headers=write_headers(admin_csrf),
        json={"code": "DEMO-AUDIT", "name": "Audit Test Dept"},
    )
    assert dept_res.status_code == 201
    assert (
        client.patch(
            f"/api/v1/departments/{dept_res.json()['id']}",
            headers=write_headers(admin_csrf),
            json={"name": "Audit Test Dept Updated"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/admin/applications/{public_id}/decision",
            headers=write_headers(admin_csrf),
            json={"decision": "approve", "remarks": "Approved confidentially"},
        ).status_code
        == 200
    )

    # Admin reads audit events (newest first)
    audit_resp = client.get("/api/v1/admin/audit-events?page=1&page_size=20")
    assert audit_resp.status_code == 200
    body = audit_resp.json()
    assert body["total"] == 7
    assert [item["event_type"] for item in body["items"]] == [
        "certificate_generated",
        "application_approved",
        "department_updated",
        "department_created",
        "application_recommendation_added",
        "application_review_started",
        "application_submitted",
    ]
    # Sensitive remarks/form_data/verification_code must never leak through audit API
    serialized_text = str(body)
    assert "Sensitive internal note" not in serialized_text
    assert "Private remarks" not in serialized_text
    assert "Approved confidentially" not in serialized_text
    assert "<script>" not in serialized_text

    # Filters
    filtered_entity = client.get("/api/v1/admin/audit-events?entity_type=department").json()
    assert filtered_entity["total"] == 2
    filtered_actor = client.get(f"/api/v1/admin/audit-events?actor_user_id={rev_id}").json()
    assert filtered_actor["total"] == 2
    filtered_event = client.get("/api/v1/admin/audit-events?event_type=certificate_generated").json()
    assert filtered_event["total"] == 1
    assert filtered_event["items"][0]["actor"]["id"] == admin_id

    # Invalid filters & date ranges -> 422
    assert client.get("/api/v1/admin/audit-events?event_type=unknown_event").status_code == 422
    assert client.get("/api/v1/admin/audit-events?entity_type=unknown_entity").status_code == 422
    assert client.get("/api/v1/admin/audit-events?start=bad-date").status_code == 422
    assert client.get("/api/v1/admin/audit-events?start=2026-12-20&end=2026-12-18").status_code == 422

    # No update/delete HTTP API
    first_audit_id = body["items"][0]["id"]
    assert client.delete("/api/v1/admin/audit-events", headers=write_headers(admin_csrf)).status_code == 405
    assert client.patch("/api/v1/admin/audit-events", headers=write_headers(admin_csrf), json={}).status_code == 405
    assert client.delete(f"/api/v1/admin/audit-events/{first_audit_id}", headers=write_headers(admin_csrf)).status_code == 404
    assert client.patch(f"/api/v1/admin/audit-events/{first_audit_id}", headers=write_headers(admin_csrf), json={}).status_code == 404

    # ORM-level append-only enforcement
    with client.app.state.session_factory() as db:
        event_row = db.scalar(select(AuditEvent).limit(1))
        event_row.outcome = "denied"
        with pytest.raises(RuntimeError, match="append-only"):
            db.commit()
        db.rollback()

    with client.app.state.session_factory() as db:
        event_row = db.scalar(select(AuditEvent).limit(1))
        db.delete(event_row)
        with pytest.raises(RuntimeError, match="append-only"):
            db.commit()
        db.rollback()

    # Metadata sanitizer strips sensitive keys
    sanitized = sanitize_audit_metadata(
        {
            "password": "secret-value",
            "csrf_token": "tok",
            "api_key": "key",
            "email": "user@example.test",
            "verification_code": "secret-code",
            "form_data": {"purpose": "hidden"},
            "department_code": "DEMO-COMP",
        }
    )
    assert sanitized == {"department_code": "DEMO-COMP"}

    # Unauthenticated access -> 401
    client.post("/api/v1/auth/logout", headers=write_headers(admin_csrf))
    assert client.get("/api/v1/admin/audit-events").status_code == 401
