from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier

from sqlalchemy import func, select
from starlette.testclient import TestClient

from app.auth import hash_password
from app.models import (
    Application,
    ApplicationStatusHistory,
    AuditEvent,
    Certificate,
    Department,
    RequestType,
    StaffDirectoryEntry,
    CampusResource,
    ResourceBooking,
    Notification,
    User,
)

ORIGIN = "http://testserver"


def register_student(client, email, student_number, department_id=None):
    if department_id is None:
        department_id = client.get("/api/v1/departments").json()["items"][0]["id"]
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


def create_privileged(client, role, email, department_id=None):
    with client.app.state.session_factory() as db:
        user = User(
            full_name=f"Demo {role.title()}",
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


def login(
    client,
    email,
    password="fictional-staff-password-1",
):
    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": ORIGIN},
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return response.json()["csrf_token"]


def write_headers(csrf):
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


def submit_character_request(client, email="fictional.student@example.test"):
    assert register_student(client, email, "DEMO-2001").status_code == 201
    csrf = login(client, email, password="fictional-student-password-1")
    response = client.post(
        "/api/v1/applications",
        headers=write_headers(csrf),
        json={
            "application_type": "character_certificate",
            "form_data": {
                "purpose": "<script>alert('demo')</script>",
                "additional_information": "Fictional test data only",
            },
        },
    )
    assert response.status_code == 201
    return response.json()["public_id"], csrf


def test_student_submission_creates_history_and_uses_profile_department(client):
    departments = client.get("/api/v1/departments").json()["items"]
    assert register_student(client, "submit@example.test", "DEMO-3001").status_code == 201
    csrf = login(
        client, "submit@example.test", password="fictional-student-password-1"
    )
    response = client.post(
        "/api/v1/applications",
        headers=write_headers(csrf),
        json={
            "application_type": "leave",
            "department_id": 999999,
            "form_data": {
                "start_date": "2026-12-18",
                "end_date": "2026-12-20",
                "reason": "Fictional family event",
            },
        },
    )
    assert response.status_code == 422
    response = client.post(
        "/api/v1/applications",
        headers=write_headers(csrf),
        json={
            "application_type": "leave",
            "form_data": {
                "start_date": "2026-12-18",
                "end_date": "2026-12-20",
                "reason": "Fictional family event",
            },
        },
    )
    assert response.status_code == 201
    assert response.json()["department"]["id"] == departments[0]["id"]
    assert response.json()["status"] == "submitted"
    details = client.get(
        f"/api/v1/applications/{response.json()['public_id']}"
    ).json()
    assert len(details["history"]) == 1
    assert details["history"][0]["event_type"] == "submitted"


def test_reviewer_must_start_review_before_remarks_and_recommendation(client):
    department_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    create_privileged(client, "reviewer", "reviewer@example.test", department_id)
    public_id, _student_csrf = submit_character_request(client)
    reviewer_csrf = login(client, "reviewer@example.test")

    early_note = client.post(
        f"/api/v1/reviewer/applications/{public_id}/review",
        headers=write_headers(reviewer_csrf),
        json={"remarks": "Reviewed", "recommendation": "recommend_approval"},
    )
    assert early_note.status_code == 409
    started = client.post(
        f"/api/v1/reviewer/applications/{public_id}/start",
        headers=write_headers(reviewer_csrf),
        json={"remarks": "Initial departmental check"},
    )
    assert started.status_code == 200
    assert started.json()["status"] == "under_review"
    note = client.post(
        f"/api/v1/reviewer/applications/{public_id}/review",
        headers=write_headers(reviewer_csrf),
        json={"remarks": "Information checked", "recommendation": "recommend_approval"},
    )
    assert note.status_code == 201
    assert note.json()["event_type"] == "recommend_approval"
    detail = client.get(f"/api/v1/applications/{public_id}").json()
    assert detail["status"] == "under_review"
    assert [event["event_type"] for event in detail["history"]] == [
        "submitted",
        "review_started",
        "recommend_approval",
    ]


def test_reviewer_cannot_access_another_department_or_make_final_decision(client):
    departments = client.get("/api/v1/departments").json()["items"]
    first_department_id = departments[0]["id"]
    second_department = client.post(
        "/api/v1/admin/unused",
        headers={"Origin": ORIGIN},
        json={},
    )
    assert second_department.status_code == 404

    admin_id = create_privileged(client, "administrator", "admin@example.test")
    admin_csrf = login(client, "admin@example.test")
    created = client.post(
        "/api/v1/departments",
        headers=write_headers(admin_csrf),
        json={"code": "DEMO-OTHER", "name": "Other Fictional Department"},
    )
    assert created.status_code == 201
    other_department_id = created.json()["id"]
    create_privileged(
        client, "reviewer", "reviewer@example.test", first_department_id
    )
    assert register_student(
        client, "other.student@example.test", "DEMO-4001", other_department_id
    ).status_code == 201
    other_student_csrf = login(
        client,
        "other.student@example.test",
        password="fictional-student-password-1",
    )
    submitted = client.post(
        "/api/v1/applications",
        headers=write_headers(other_student_csrf),
        json={
            "application_type": "document_request",
            "form_data": {
                "document_type": "Enrollment letter",
                "purpose": "Fictional internship",
            },
        },
    )
    assert submitted.status_code == 201

    reviewer_csrf = login(client, "reviewer@example.test")
    queue = client.get("/api/v1/reviewer/applications").json()
    assert queue["total"] == 0
    public_id = submitted.json()["public_id"]
    assert client.get(f"/api/v1/applications/{public_id}").status_code == 404
    assert client.post(
        f"/api/v1/reviewer/applications/{public_id}/start",
        headers=write_headers(reviewer_csrf),
        json={},
    ).status_code == 404
    assert client.post(
        f"/api/v1/admin/applications/{public_id}/decision",
        headers=write_headers(reviewer_csrf),
        json={"decision": "approve"},
    ).status_code == 403
    assert admin_id > 0


def test_admin_approval_generates_safe_demo_certificate_and_verification(client):
    create_privileged(client, "administrator", "admin@example.test")
    public_id, _ = submit_character_request(client)
    admin_csrf = login(client, "admin@example.test")
    approved = client.post(
        f"/api/v1/admin/applications/{public_id}/decision",
        headers=write_headers(admin_csrf),
        json={"decision": "approve"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    certificate = approved.json()["certificate"]
    assert certificate["verification_code"]
    with client.app.state.session_factory() as db:
        rows = db.scalars(select(Certificate)).all()
        assert len(rows) == 1

    student_csrf = login(
        client,
        "fictional.student@example.test",
        password="fictional-student-password-1",
    )
    assert student_csrf
    download = client.get(
        f"/api/v1/certificates/{public_id}/download"
    )
    assert download.status_code == 200
    assert "DEMONSTRATION ONLY — NOT AN OFFICIAL UNIVERSITY CERTIFICATE" in download.text
    assert "<script>" not in download.text
    assert "&lt;script&gt;" in download.text

    with client.app.state.session_factory() as db:
        department_id = db.scalar(
            select(Department).order_by(Department.id).limit(1)
        ).id
    assert register_student(
        client,
        "other.student@example.test",
        "S-OTHER",
        department_id,
    ).status_code == 201
    login(
        client,
        "other.student@example.test",
        password="fictional-student-password-1",
    )
    cross_student = client.get(
        f"/api/v1/certificates/{public_id}/download"
    )
    assert cross_student.status_code == 404

    create_privileged(
        client, "reviewer", "certificate.reviewer@example.test", department_id
    )
    login(client, "certificate.reviewer@example.test")
    reviewer_download = client.get(
        f"/api/v1/certificates/{public_id}/download"
    )
    assert reviewer_download.status_code == 403

    verification = client.get(
        f"/api/v1/public/certificates/verify/{certificate['verification_code']}"
    )
    assert verification.status_code == 200
    assert verification.json()["valid"] is True
    assert "student_number" not in verification.json()
    assert "full_name" not in verification.json()
    unknown = client.get("/api/v1/public/certificates/verify/not-a-real-code")
    assert unknown.json() == {"valid": False, "is_demo": True}


def test_admin_rejection_requires_reason_and_terminal_decision_cannot_repeat(client):
    create_privileged(client, "administrator", "admin@example.test")
    public_id, _ = submit_character_request(client)
    admin_csrf = login(client, "admin@example.test")
    endpoint = f"/api/v1/admin/applications/{public_id}/decision"
    missing_reason = client.post(
        endpoint,
        headers=write_headers(admin_csrf),
        json={"decision": "reject"},
    )
    assert missing_reason.status_code == 422
    rejected = client.post(
        endpoint,
        headers=write_headers(admin_csrf),
        json={"decision": "reject", "remarks": "Fictional missing requirement"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    again = client.post(
        endpoint,
        headers=write_headers(admin_csrf),
        json={"decision": "approve"},
    )
    assert again.status_code == 409
    assert client.get(f"/api/v1/certificates/{public_id}/download").status_code == 404
    with client.app.state.session_factory() as db:
        app_record = db.scalar(
            select(Application).where(Application.public_id == public_id)
        )
        assert app_record.status == "rejected"
        assert app_record.certificate is None


def test_approved_leave_and_document_requests_do_not_create_certificates(client):
    create_privileged(client, "administrator", "admin@example.test")
    assert register_student(client, "leave@example.test", "DEMO-5001").status_code == 201
    student_csrf = login(
        client, "leave@example.test", password="fictional-student-password-1"
    )
    response = client.post(
        "/api/v1/applications",
        headers=write_headers(student_csrf),
        json={
            "application_type": "leave",
            "form_data": {
                "start_date": "2026-12-18",
                "end_date": "2026-12-19",
                "reason": "Fictional personal matter",
            },
        },
    )
    assert response.status_code == 201
    admin_csrf = login(client, "admin@example.test")
    decision = client.post(
        f"/api/v1/admin/applications/{response.json()['public_id']}/decision",
        headers=write_headers(admin_csrf),
        json={"decision": "approve"},
    )
    assert decision.status_code == 200
    assert decision.json()["certificate"] is None
    with client.app.state.session_factory() as db:
        assert db.scalar(select(Certificate)) is None


def test_dashboard_statistics_match_database_records(client):
    assert register_student(client, "stats@example.test", "DEMO-6001").status_code == 201
    student_csrf = login(
        client, "stats@example.test", password="fictional-student-password-1"
    )
    created = client.post(
        "/api/v1/applications",
        headers=write_headers(student_csrf),
        json={
            "application_type": "document_request",
            "form_data": {
                "document_type": "Study confirmation",
                "purpose": "Fictional use",
            },
        },
    )
    assert created.status_code == 201
    create_privileged(client, "administrator", "admin@example.test")
    admin_csrf = login(client, "admin@example.test")
    stats = client.get("/api/v1/admin/dashboard/stats")

    assert stats.status_code == 200
    assert stats.json()["total_applications"] == 1
    assert stats.json()["by_status"]["submitted"] == 1
    assert stats.json()["by_type"]["document_request"] == 1
    assert stats.json()["pending_applications"] == 1
    assert sum(stats.json()["pending_age_buckets"].values()) == 1


def test_conflicting_concurrent_admin_decisions_have_single_winner(client):
    create_privileged(client, "administrator", "admin@example.test")
    public_id, _ = submit_character_request(client)
    first_csrf = login(client, "admin@example.test")
    second = TestClient(client.app)
    with second:
        second_csrf = login(second, "admin@example.test")
        barrier = Barrier(2)

        def decide(test_client, token, choice):
            barrier.wait(timeout=5)
            return test_client.post(
                f"/api/v1/admin/applications/{public_id}/decision",
                headers=write_headers(token),
                json={
                    "decision": choice,
                    "remarks": "Concurrent fictional decision"
                    if choice == "reject"
                    else None,
                },
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(decide, client, first_csrf, "approve")
            second_result = pool.submit(decide, second, second_csrf, "reject")
            responses = [first.result(timeout=20), second_result.result(timeout=20)]
    assert sorted(response.status_code for response in responses) == [200, 409]
    with client.app.state.session_factory() as db:
        final_state = db.scalar(
            select(Application.status).where(Application.public_id == public_id)
        )
        final_events = db.scalars(
            select(ApplicationStatusHistory).where(
                ApplicationStatusHistory.application_id
                == select(Application.id)
                .where(Application.public_id == public_id)
                .scalar_subquery(),
                ApplicationStatusHistory.event_type.in_(("approved", "rejected")),
            )
        ).all()
        assert final_state in {"approved", "rejected"}
        assert len(final_events) == 1


def test_department_directory_permissions_and_crud(client):
    departments = client.get("/api/v1/departments").json()["items"]
    department_id = departments[0]["id"]
    create_privileged(client, "administrator", "directory.admin@example.test")
    admin_csrf = login(client, "directory.admin@example.test")

    created = client.post(
        "/api/v1/staff-directory",
        headers=write_headers(admin_csrf),
        json={
            "display_name": "Verified Staff Member",
            "designation": "Academic Advisor",
            "department_id": department_id,
            "category": "staff",
            "office_location": "Block A",
            "public_email": "staff@example.test",
        },
    )
    assert created.status_code == 201

    reviewer_id = create_privileged(
        client, "reviewer", "directory.reviewer@example.test", department_id
    )
    assert reviewer_id
    reviewer_csrf = login(client, "directory.reviewer@example.test")
    prohibited = client.post(
        "/api/v1/staff-directory",
        headers=write_headers(reviewer_csrf),
        json={
            "display_name": "Unauthorized Entry",
            "department_id": department_id,
            "category": "staff",
        },
    )
    assert prohibited.status_code == 403

    assert register_student(
        client, "directory.student@example.test", "DIR-1001", department_id
    ).status_code == 201
    student_csrf = login(
        client, "directory.student@example.test",
        password="fictional-student-password-1",
    )
    patch_student = client.patch(
        f"/api/v1/staff-directory/{created.json()['id']}",
        headers=write_headers(student_csrf),
        json={"designation": "Unauthorized"},
    )
    assert patch_student.status_code == 403

    directory = client.get(
        f"/api/v1/staff-directory?department_id={department_id}"
    )
    assert directory.status_code == 200
    assert directory.json()["total"] == 1

    admin_csrf = login(client, "directory.admin@example.test")
    deactivated = client.patch(
        f"/api/v1/staff-directory/{created.json()['id']}",
        headers=write_headers(admin_csrf),
        json={"is_active": False},
    )
    assert deactivated.status_code == 200

    with client.app.state.session_factory() as db:
        entry = db.scalar(select(StaffDirectoryEntry))
        assert entry is not None
        assert entry.is_active is False


def test_department_detail_scope_and_real_statistics(client):
    departments = client.get("/api/v1/departments").json()["items"]
    department_id = departments[0]["id"]
    assert register_student(
        client, "department.detail@example.test", "DPT-1001", department_id
    ).status_code == 201
    student_csrf = login(
        client, "department.detail@example.test",
        password="fictional-student-password-1",
    )
    detail = client.get(f"/api/v1/departments/{department_id}")
    assert detail.status_code == 200
    assert detail.json()["student_count"] == 1
    assert detail.json()["application_statuses"] == {}

    other_department_id = departments[1]["id"]
    prohibited = client.get(f"/api/v1/departments/{other_department_id}")
    assert prohibited.status_code == 404
    assert student_csrf


def test_main_pages_and_static_assets_load(client):
    for path in (
        "/",
        "/login",
        "/register",
        "/applications/new",
        "/applications/demo-reference",
        "/verify",
    ):
        response = client.get(path)
        assert response.status_code == 200
        assert "<!doctype html>" in response.text.lower()
    assert client.get("/static/css/app.css").status_code == 200
    assert client.get("/static/js/app.js").status_code == 200


def test_admin_department_management_and_safe_deactivation(client):
    create_privileged(client, "administrator", "admin@example.test")
    csrf = login(client, "admin@example.test")
    created = client.post(
        "/api/v1/departments",
        headers=write_headers(csrf),
        json={"code": "demo-new", "name": "New Fictional Department"},
    )
    assert created.status_code == 201
    department = created.json()
    assert department["code"] == "DEMO-NEW"
    deactivated = client.patch(
        f"/api/v1/departments/{department['id']}",
        headers=write_headers(csrf),
        json={"is_active": False},
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False


def test_request_for_information_loop_and_duplicate_notifications(client):
    department_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    create_privileged(client, "reviewer", "workflow.reviewer@example.test", department_id)
    create_privileged(client, "administrator", "workflow.admin@example.test")
    assert register_student(
        client, "workflow.student@example.test", "WF-1001", department_id
    ).status_code == 201

    student_csrf = login(
        client, "workflow.student@example.test",
        password="fictional-student-password-1",
    )
    submitted = client.post(
        "/api/v1/applications",
        headers=write_headers(student_csrf),
        json={
            "application_type": "character_certificate",
            "form_data": {"purpose": "Workflow verification"},
        },
    )
    assert submitted.status_code == 201
    public_id = submitted.json()["public_id"]

    reviewer_csrf = login(client, "workflow.reviewer@example.test")
    assert client.post(
        f"/api/v1/reviewer/applications/{public_id}/start",
        headers=write_headers(reviewer_csrf),
        json={"remarks": "Initial review"},
    ).status_code == 200
    requested = client.post(
        f"/api/v1/reviewer/applications/{public_id}/information-request",
        headers=write_headers(reviewer_csrf),
        json={"message": "Please provide an additional purpose detail."},
    )
    assert requested.status_code == 200
    assert requested.json()["status"] == "information_requested"

    student_csrf = login(
        client, "workflow.student@example.test",
        password="fictional-student-password-1",
    )
    response = client.post(
        f"/api/v1/applications/{public_id}/information-response",
        headers=write_headers(student_csrf),
        json={"response_data": {"additional_information": "Fictional supporting detail"}},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "under_review"

    student_inbox = client.get("/api/v1/notifications").json()
    student_items = [
        item for item in student_inbox["items"]
        if item["notification_type"] == "application_information_requested"
    ]
    assert len(student_items) == 1

    reviewer_csrf = login(client, "workflow.reviewer@example.test")
    recommendation = client.post(
        f"/api/v1/reviewer/applications/{public_id}/review",
        headers=write_headers(reviewer_csrf),
        json={"remarks": "Information received", "recommendation": "recommend_approval"},
    )
    assert recommendation.status_code == 201

    admin_csrf = login(client, "workflow.admin@example.test")
    decision = client.post(
        f"/api/v1/admin/applications/{public_id}/decision",
        headers=write_headers(admin_csrf),
        json={"decision": "approve"},
    )
    assert decision.status_code == 200


def test_inactive_and_invalid_dynamic_request_types(client):
    department_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    create_privileged(client, "administrator", "catalog.admin@example.test")
    admin_csrf = login(client, "catalog.admin@example.test")

    create_result = client.post(
        "/api/v1/admin/request-types",
        headers=write_headers(admin_csrf),
        json={
            "code": "profile_note",
            "name": "Profile note",
            "description": "Controlled fictional profile note",
            "category": "administrative",
            "routing_department_id": department_id,
            "requires_recommendation": True,
            "requires_final_approval": True,
            "generates_document": False,
            "form_fields": [
                {
                    "key": "note",
                    "label": "Note",
                    "type": "textarea",
                    "required": True,
                    "max_length": 300,
                }
            ],
        },
    )
    assert create_result.status_code == 201

    assert register_student(
        client, "catalog.student@example.test", "CAT-1001", department_id
    ).status_code == 201
    student_csrf = login(
        client, "catalog.student@example.test",
        password="fictional-student-password-1",
    )
    invalid = client.post(
        "/api/v1/applications",
        headers=write_headers(student_csrf),
        json={"application_type": "profile_note", "form_data": {"unknown": "value"}},
    )
    assert invalid.status_code == 422

    admin_csrf = login(client, "catalog.admin@example.test")
    deactivate = client.patch(
        "/api/v1/admin/request-types/profile_note",
        headers=write_headers(admin_csrf),
        json={"is_active": False},
    )
    assert deactivate.status_code == 200
    student_csrf = login(
        client, "catalog.student@example.test",
        password="fictional-student-password-1",
    )
    inactive = client.post(
        "/api/v1/applications",
        headers=write_headers(student_csrf),
        json={"application_type": "profile_note", "form_data": {"note": "Valid content"}},
    )
    assert inactive.status_code == 409

def test_profile_correction_approval_updates_exactly_once(client):
    department_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    create_privileged(client, "reviewer", "profile.reviewer@example.test", department_id)
    create_privileged(client, "administrator", "profile.admin@example.test")
    assert register_student(
        client, "profile.student@example.test", "PROFILE-1001", department_id
    ).status_code == 201

    student_csrf = login(
        client, "profile.student@example.test",
        password="fictional-student-password-1",
    )
    submitted = client.post(
        "/api/v1/applications",
        headers=write_headers(student_csrf),
        json={
            "application_type": "profile_correction",
            "form_data": {
                "field_name": "degree_program",
                "proposed_value": "Verified Degree Program",
                "reason": "Institutional record correction.",
            },
        },
    )
    assert submitted.status_code == 201
    public_id = submitted.json()["public_id"]

    duplicate = client.post(
        "/api/v1/applications",
        headers=write_headers(student_csrf),
        json={
            "application_type": "profile_correction",
            "form_data": {
                "field_name": "degree_program",
                "proposed_value": "Duplicate Value",
                "reason": "Duplicate attempt.",
            },
        },
    )
    assert duplicate.status_code == 409

    reviewer_csrf = login(client, "profile.reviewer@example.test")
    assert client.post(
        f"/api/v1/reviewer/applications/{public_id}/review",
        headers=write_headers(reviewer_csrf),
        json={"remarks": "Record evidence reviewed", "recommendation": "recommend_approval"},
    ).status_code == 409
    assert client.post(
        f"/api/v1/reviewer/applications/{public_id}/start",
        headers=write_headers(reviewer_csrf),
        json={"remarks": "Starting profile review"},
    ).status_code == 200
    assert client.post(
        f"/api/v1/reviewer/applications/{public_id}/review",
        headers=write_headers(reviewer_csrf),
        json={"remarks": "Record evidence reviewed", "recommendation": "recommend_approval"},
    ).status_code == 201

    admin_csrf = login(client, "profile.admin@example.test")
    decision = client.post(
        f"/api/v1/admin/applications/{public_id}/decision",
        headers=write_headers(admin_csrf),
        json={"decision": "approve", "remarks": "Verified correction"},
    )
    assert decision.status_code == 200
    second = client.post(
        f"/api/v1/admin/applications/{public_id}/decision",
        headers=write_headers(admin_csrf),
        json={"decision": "approve"},
    )
    assert second.status_code == 409

    student_csrf = login(
        client, "profile.student@example.test",
        password="fictional-student-password-1",
    )
    assert student_csrf
    profile = client.get("/api/v1/users/me")
    assert profile.status_code == 200
    assert profile.json()["user"]["degree_program"] == "Verified Degree Program"


def test_profile_correction_rejection_leaves_profile_unchanged(client):
    department_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    create_privileged(client, "reviewer", "reject.reviewer@example.test", department_id)
    create_privileged(client, "administrator", "reject.admin@example.test")
    assert register_student(
        client, "reject.student@example.test", "REJECT-1001", department_id
    ).status_code == 201
    student_csrf = login(
        client, "reject.student@example.test",
        password="fictional-student-password-1",
    )
    submitted = client.post(
        "/api/v1/applications",
        headers=write_headers(student_csrf),
        json={
            "application_type": "profile_correction",
            "form_data": {
                "field_name": "current_semester",
                "proposed_value": "Semester 8",
                "reason": "Correction review",
            },
        },
    )
    assert submitted.status_code == 201
    public_id = submitted.json()["public_id"]

    admin_csrf = login(client, "reject.admin@example.test")
    rejected = client.post(
        f"/api/v1/admin/applications/{public_id}/decision",
        headers=write_headers(admin_csrf),
        json={"decision": "reject", "remarks": "Insufficient evidence"},
    )
    assert rejected.status_code == 200

    with client.app.state.session_factory() as db:
        user = db.scalar(
            select(User).where(User.email == "reject.student@example.test")
        )
        assert user.current_semester is None


def test_student_profile_direct_edit_restricted_fields_are_forbidden(client):
    department_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    assert register_student(
        client, "restricted.profile@example.test", "REST-1001", department_id
    ).status_code == 201
    csrf = login(
        client, "restricted.profile@example.test",
        password="fictional-student-password-1",
    )
    profile = client.patch(
        "/api/v1/users/me",
        headers=write_headers(csrf),
        json={"role": "administrator"},
    )
    assert profile.status_code == 422
    restricted = client.patch(
        "/api/v1/users/me",
        headers=write_headers(csrf),
        json={"contact_number": "+1-555-0100"},
    )
    assert restricted.status_code == 200
    assert restricted.json()["user"]["contact_number"] == "+1-555-0100"


def test_resource_booking_conflict_capacity_and_approval(client):
    departments = client.get("/api/v1/departments").json()["items"]
    department_id = departments[0]["id"]
    create_privileged(client, "administrator", "resource.admin@example.test")
    admin_csrf = login(client, "resource.admin@example.test")
    created = client.post(
        "/api/v1/resources",
        headers=write_headers(admin_csrf),
        json={
            "code": "ROOM-101",
            "name": "Conference Room",
            "resource_type": "meeting_room",
            "department_id": department_id,
            "building": "Block A",
            "room_number": "101",
            "capacity": 10,
            "facilities": ["Projector"],
            "opening_time": "08:00",
            "closing_time": "20:00",
        },
    )
    assert created.status_code == 201
    resource_id = created.json()["id"]

    assert register_student(
        client, "resource.student@example.test", "RES-1001", department_id
    ).status_code == 201
    student_csrf = login(
        client, "resource.student@example.test",
        password="fictional-student-password-1",
    )
    booking = client.post(
        "/api/v1/resources/bookings",
        headers=write_headers(student_csrf),
        json={
            "resource_id": resource_id,
            "booking_date": "2027-12-18",
            "start_time": "10:00",
            "end_time": "11:00",
            "purpose": "Academic meeting",
            "attendee_count": 6,
        },
    )
    assert booking.status_code == 200
    public_id = booking.json()["public_id"]

    admin_csrf = login(client, "resource.admin@example.test")
    approved = client.post(
        f"/api/v1/resources/bookings/{public_id}/decision",
        headers=write_headers(admin_csrf),
        json={"decision": "approve"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    student_csrf = login(
        client, "resource.student@example.test",
        password="fictional-student-password-1",
    )
    second = client.post(
        "/api/v1/resources/bookings",
        headers=write_headers(student_csrf),
        json={
            "resource_id": resource_id,
            "booking_date": "2027-12-18",
            "start_time": "10:30",
            "end_time": "11:30",
            "purpose": "Conflicting meeting",
            "attendee_count": 4,
        },
    )
    assert second.status_code == 409

    adjacent = client.post(
        "/api/v1/resources/bookings",
        headers=write_headers(student_csrf),
        json={
            "resource_id": resource_id,
            "booking_date": "2027-12-18",
            "start_time": "11:00",
            "end_time": "12:00",
            "purpose": "Back-to-back meeting",
            "attendee_count": 4,
        },
    )
    assert adjacent.status_code == 200

    capacity = client.post(
        "/api/v1/resources/bookings",
        headers=write_headers(student_csrf),
        json={
            "resource_id": resource_id,
            "booking_date": "2027-12-19",
            "start_time": "10:00",
            "end_time": "11:00",
            "purpose": "Oversized meeting",
            "attendee_count": 11,
        },
    )
    assert capacity.status_code == 422


def test_resource_booking_approval_revalidates_current_capacity_and_status(client):
    department_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    create_privileged(client, "administrator", "resource.revalidation.admin@example.test")
    admin_email = "resource.revalidation.admin@example.test"
    student_email = "resource.revalidation.student@example.test"
    assert register_student(
        client, student_email, "RES-REV-1001", department_id,
    ).status_code == 201
    booking_date = (date.today() + timedelta(days=30)).isoformat()

    def create_resource(code):
        admin_csrf = login(client, admin_email)
        response = client.post(
            "/api/v1/resources",
            headers=write_headers(admin_csrf),
            json={
                "code": code,
                "name": f"Demonstration {code}",
                "resource_type": "meeting_room",
                "department_id": department_id,
                "capacity": 10,
                "opening_time": "08:00",
                "closing_time": "20:00",
            },
        )
        assert response.status_code == 201
        return response.json()["id"]

    def submit_booking(resource_id, attendee_count, requested_date=booking_date):
        student_csrf = login(
            client,
            student_email,
            password="fictional-student-password-1",
        )
        response = client.post(
            "/api/v1/resources/bookings",
            headers=write_headers(student_csrf),
            json={
                "resource_id": resource_id,
                "booking_date": requested_date,
                "start_time": "10:00",
                "end_time": "11:00",
                "purpose": "Fictional resource approval verification",
                "attendee_count": attendee_count,
            },
        )
        assert response.status_code == 200
        return response.json()["public_id"]

    def decide(public_id, decision="approve", remarks=None):
        admin_csrf = login(client, admin_email)
        return client.post(
            f"/api/v1/resources/bookings/{public_id}/decision",
            headers=write_headers(admin_csrf),
            json={"decision": decision, "remarks": remarks},
        )

    def assert_pending_without_decision_audit(public_id):
        with client.app.state.session_factory() as db:
            booking = db.scalar(
                select(ResourceBooking).where(ResourceBooking.public_id == public_id)
            )
            decision_events = db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.event_type == "resource_booking_decided",
                    AuditEvent.entity_id == public_id,
                )
            )
        assert booking.status == "requested"
        assert decision_events == 0

    capacity_resource_id = create_resource("APPROVAL-CAP-01")
    over_capacity_booking = submit_booking(capacity_resource_id, 8)
    admin_csrf = login(client, admin_email)
    capacity_update = client.patch(
        f"/api/v1/resources/{capacity_resource_id}",
        headers=write_headers(admin_csrf),
        json={"capacity": 5},
    )
    assert capacity_update.status_code == 200
    capacity_conflict = decide(over_capacity_booking)
    assert capacity_conflict.status_code == 409
    assert capacity_conflict.json()["error"]["code"] == "capacity_conflict"
    assert_pending_without_decision_audit(over_capacity_booking)

    inactive_resource_id = create_resource("APPROVAL-INACTIVE-01")
    inactive_booking = submit_booking(inactive_resource_id, 4)
    admin_csrf = login(client, admin_email)
    deactivated = client.patch(
        f"/api/v1/resources/{inactive_resource_id}",
        headers=write_headers(admin_csrf),
        json={"is_active": False},
    )
    assert deactivated.status_code == 200
    inactive_conflict = decide(inactive_booking)
    assert inactive_conflict.status_code == 409
    assert inactive_conflict.json()["error"]["code"] == "resource_unavailable"
    assert_pending_without_decision_audit(inactive_booking)

    maintenance_resource_id = create_resource("APPROVAL-MAINTENANCE-01")
    maintenance_booking = submit_booking(maintenance_resource_id, 4)
    admin_csrf = login(client, admin_email)
    under_maintenance = client.patch(
        f"/api/v1/resources/{maintenance_resource_id}",
        headers=write_headers(admin_csrf),
        json={"is_maintenance": True},
    )
    assert under_maintenance.status_code == 200
    maintenance_conflict = decide(maintenance_booking)
    assert maintenance_conflict.status_code == 409
    assert maintenance_conflict.json()["error"]["code"] == "resource_unavailable"
    assert_pending_without_decision_audit(maintenance_booking)

    normal_resource_id = create_resource("APPROVAL-NORMAL-01")
    normal_booking = submit_booking(normal_resource_id, 4)
    approved = decide(normal_booking)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    rejected_booking = submit_booking(
        normal_resource_id,
        4,
        (date.today() + timedelta(days=31)).isoformat(),
    )
    rejected = decide(
        rejected_booking,
        decision="reject",
        remarks="Fictional demonstration rejection",
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    already_decided = decide(rejected_booking)
    assert already_decided.status_code == 409
    assert already_decided.json()["error"]["code"] == "booking_already_decided"


def test_resource_cancellation_and_maintenance(client):
    department_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    create_privileged(client, "administrator", "maintenance.admin@example.test")
    admin_csrf = login(client, "maintenance.admin@example.test")
    resource = client.post(
        "/api/v1/resources",
        headers=write_headers(admin_csrf),
        json={
            "code": "LAB-201",
            "name": "Computer Lab",
            "resource_type": "computer_lab",
            "department_id": department_id,
            "capacity": 20,
        },
    )
    assert resource.status_code == 201
    resource_id = resource.json()["id"]

    assert register_student(
        client, "maintenance.student@example.test", "MNT-1001", department_id
    ).status_code == 201
    student_csrf = login(
        client, "maintenance.student@example.test",
        password="fictional-student-password-1",
    )
    booking = client.post(
        "/api/v1/resources/bookings",
        headers=write_headers(student_csrf),
        json={
            "resource_id": resource_id,
            "booking_date": "2027-12-20",
            "start_time": "13:00",
            "end_time": "14:00",
            "purpose": "Lab session",
            "attendee_count": 12,
        },
    )
    assert booking.status_code == 200
    public_id = booking.json()["public_id"]

    admin_csrf = login(client, "maintenance.admin@example.test")
    approved = client.post(
        f"/api/v1/resources/bookings/{public_id}/decision",
        headers=write_headers(admin_csrf),
        json={"decision": "approve"},
    )
    assert approved.status_code == 200

    maintenance = client.post(
        "/api/v1/resources/maintenance",
        headers=write_headers(admin_csrf),
        json={
            "resource_id": resource_id,
            "start_at": "2027-12-20T12:00:00",
            "end_at": "2027-12-20T15:00:00",
            "reason": "Planned equipment maintenance",
        },
    )
    assert maintenance.status_code == 200

    student_csrf = login(
        client, "maintenance.student@example.test",
        password="fictional-student-password-1",
    )
    cancelled = client.post(
        f"/api/v1/resources/bookings/{public_id}/cancel",
        headers=write_headers(student_csrf),
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"


def test_reviewer_resource_queue_and_maintenance_history(client):
    department_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    create_privileged(client, "administrator", "queue.admin@example.test")
    create_privileged(client, "reviewer", "queue.reviewer@example.test", department_id)
    admin_csrf = login(client, "queue.admin@example.test")
    resource = client.post(
        "/api/v1/resources",
        headers=write_headers(admin_csrf),
        json={
            "code": "QUEUE-101",
            "name": "Queue Room",
            "resource_type": "meeting_room",
            "department_id": department_id,
            "capacity": 8,
        },
    )
    assert resource.status_code == 201
    assert register_student(
        client, "queue.student@example.test", "QUEUE-1001", department_id
    ).status_code == 201
    student_csrf = login(
        client, "queue.student@example.test",
        password="fictional-student-password-1",
    )
    booking = client.post(
        "/api/v1/resources/bookings",
        headers=write_headers(student_csrf),
        json={
            "resource_id": resource.json()["id"],
            "booking_date": "2027-12-21",
            "start_time": "10:00",
            "end_time": "11:00",
            "purpose": "Department queue verification",
            "attendee_count": 5,
        },
    )
    assert booking.status_code == 200

    student_decision_csrf = login(
        client, "queue.student@example.test",
        password="fictional-student-password-1",
    )
    decision_endpoint = (
        f"/api/v1/resources/bookings/{booking.json()['public_id']}/decision"
    )
    assert client.post(
        decision_endpoint,
        headers=write_headers(student_decision_csrf),
        json={"decision": "approve"},
    ).status_code == 403

    reviewer_csrf = login(client, "queue.reviewer@example.test")
    assert client.post(
        decision_endpoint,
        headers=write_headers(reviewer_csrf),
        json={"decision": "approve"},
    ).status_code == 403
    queue = client.get(
        "/api/v1/resources/reviewer/bookings",
        headers={"Origin": ORIGIN, "X-CSRF-Token": reviewer_csrf},
    )
    assert queue.status_code == 200
    assert queue.json()["total"] == 1
    assert queue.json()["items"][0]["purpose"] == "Department queue verification"

    admin_csrf = login(client, "queue.admin@example.test")
    maintenance = client.post(
        "/api/v1/resources/maintenance",
        headers=write_headers(admin_csrf),
        json={
            "resource_id": resource.json()["id"],
            "start_at": "2027-12-21T12:00:00",
            "end_at": "2027-12-21T13:00:00",
            "reason": "Queue test maintenance",
        },
    )
    assert maintenance.status_code == 200
    history = client.get("/api/v1/resources/maintenance")
    assert history.status_code == 200
    assert history.json()["total"] == 1

    schedule = client.get(
        f"/api/v1/resources/schedule?resource_id={resource.json()['id']}"
    )
    assert schedule.status_code == 200
    assert "purpose" not in schedule.json()["items"][0]


def test_concurrent_resource_approval_serializes_conflicts(client):
    department_id = client.get("/api/v1/departments").json()["items"][0]["id"]
    create_privileged(client, "administrator", "concurrency.admin@example.test")
    admin_csrf = login(client, "concurrency.admin@example.test")
    resource = client.post(
        "/api/v1/resources",
        headers=write_headers(admin_csrf),
        json={
            "code": "CONCURRENT-101",
            "name": "Concurrent Room",
            "resource_type": "meeting_room",
            "department_id": department_id,
            "capacity": 10,
        },
    )
    assert resource.status_code == 201
    assert register_student(
        client, "concurrency.student@example.test", "CONC-1001", department_id
    ).status_code == 201
    student_csrf = login(
        client, "concurrency.student@example.test",
        password="fictional-student-password-1",
    )
    public_ids = []
    for start_time, end_time in (("10:00", "11:00"), ("10:30", "11:30")):
        booking = client.post(
            "/api/v1/resources/bookings",
            headers=write_headers(student_csrf),
            json={
                "resource_id": resource.json()["id"],
                "booking_date": "2027-12-22",
                "start_time": start_time,
                "end_time": end_time,
                "purpose": "Concurrent approval test",
                "attendee_count": 4,
            },
        )
        assert booking.status_code == 200
        public_ids.append(booking.json()["public_id"])

    with client.app.state.session_factory() as db:
        audit_before = db.scalar(select(func.count()).select_from(AuditEvent))
        notification_before = db.scalar(select(func.count()).select_from(Notification))

    second = TestClient(client.app)
    with second:
        second_csrf = login(second, "concurrency.admin@example.test")
        first_csrf = login(client, "concurrency.admin@example.test")
        barrier = Barrier(2)

        def decide(test_client, csrf, public_id):
            barrier.wait(timeout=5)
            return test_client.post(
                f"/api/v1/resources/bookings/{public_id}/decision",
                headers=write_headers(csrf),
                json={"decision": "approve"},
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(decide, client, first_csrf, public_ids[0]),
                pool.submit(decide, second, second_csrf, public_ids[1]),
            ]
            responses = [future.result(timeout=20) for future in futures]

    assert sorted(response.status_code for response in responses) == [200, 409]
    with client.app.state.session_factory() as db:
        statuses = db.scalars(
            select(ResourceBooking.status).where(ResourceBooking.public_id.in_(public_ids))
        ).all()
        assert statuses.count("approved") == 1
        audit_after = db.scalar(select(func.count()).select_from(AuditEvent))
        notification_after = db.scalar(select(func.count()).select_from(Notification))
        assert audit_after == audit_before + 1
        assert notification_after == notification_before + 1


def test_local_assistant_is_available_without_gemini(client):
    response = client.post(
        "/api/v1/ai/assistant",
        headers={"Origin": ORIGIN},
        json={"question": "Where is the library?"},
    )
    assert response.status_code == 200
    assert response.json()["evidence_found"] is False
    assert response.json()["sources"] == []
    assert "could not find sufficient information" in response.json()["answer"]


def test_database_initialization_preserves_existing_accounts(client):
    create_privileged(client, "administrator", "preserved-admin@example.test")
    from app.database import initialize_database

    initialize_database(
        client.app.state.engine,
        client.app.state.session_factory,
        environment=client.app.state.settings.environment,
    )
    with client.app.state.session_factory() as db:
        preserved = db.scalar(
            select(User).where(User.email == "preserved-admin@example.test")
        )
        departments = db.scalars(select(Department)).all()
    assert preserved is not None
    assert len(departments) == 2
