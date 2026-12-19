from __future__ import annotations

import secrets
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.auth import AuthContext, api_error
from app.models import (
    Application,
    ApplicationStatusHistory,
    Certificate,
    Department,
    User,
    utc_now,
)
from app.schemas import validate_application_form
from app.services.workflow_service import resolve_request_submission, validate_dynamic_form
from app.services.audit_service import record_audit_event
from app.services.certificate_service import build_certificate_record
from app.services.notification_service import (
    create_notification,
    notify_application_decided,
    notify_application_submitted,
    notify_review_started,
    notify_reviewer_note_added,
)

_APPLICATION_DETAIL_OPTIONS = (
    joinedload(Application.department),
    joinedload(Application.student),
    joinedload(Application.certificate),
    joinedload(Application.status_history).joinedload(
        ApplicationStatusHistory.actor
    ),
)


def can_access_application(application: Application, auth: AuthContext) -> bool:
    if auth.user.role == "administrator":
        return True
    if auth.user.role == "student":
        return application.student_id == auth.user.id
    return (
        auth.user.role == "reviewer"
        and application.department_id == auth.user.department_id
    )


_PROFILE_CORRECTION_FIELDS = frozenset({
    "full_name",
    "student_number",
    "degree_program",
    "admission_year",
    "current_semester",
    "enrollment_status",
})


def _prepare_profile_correction(
    db: Session,
    student: Any,
    form_data: dict[str, Any],
) -> dict[str, Any]:
    field_name = str(form_data.get("field_name", "")).strip()
    proposed = str(form_data.get("proposed_value", "")).strip()
    reason = str(form_data.get("reason", "")).strip()
    if field_name not in _PROFILE_CORRECTION_FIELDS:
        raise api_error(422, "invalid_profile_field", "Unsupported profile field.")
    if not proposed:
        raise api_error(422, "invalid_profile_correction", "Proposed value is required.")
    if not reason:
        raise api_error(422, "invalid_profile_correction", "Reason is required.")

    original = getattr(student, field_name)
    if field_name == "admission_year":
        try:
            parsed = int(proposed)
        except ValueError as exc:
            raise api_error(422, "invalid_profile_correction", "Admission year must be numeric.") from exc
        if parsed < 1900 or parsed > 2100:
            raise api_error(422, "invalid_profile_correction", "Admission year is outside the allowed range.")
        proposed = str(parsed)
    elif field_name == "student_number":
        proposed = proposed.strip().upper()
        if len(proposed) > 40:
            raise api_error(422, "invalid_profile_correction", "Student number is too long.")
        existing = db.scalar(
            select(User.id).where(
                User.student_number == proposed,
                User.id != student.id,
            )
        )
        if existing is not None:
            raise api_error(409, "student_number_in_use", "That student number is already used.")
    elif field_name in {"full_name", "degree_program"}:
        if len(proposed) > 160:
            raise api_error(422, "invalid_profile_correction", "The proposed value is too long.")
    elif field_name == "current_semester":
        if len(proposed) > 40:
            raise api_error(422, "invalid_profile_correction", "Semester is too long.")
    elif field_name == "enrollment_status":
        allowed_statuses = {"active", "leave", "suspended", "graduated"}
        if proposed.lower() not in allowed_statuses:
            raise api_error(422, "invalid_profile_correction", "Unsupported enrollment status.")
        proposed = proposed.lower()

    active_statuses = ("submitted", "under_review", "information_requested")
    duplicate = db.scalar(
        select(Application.id)
        .where(
            Application.student_id == student.id,
            Application.application_type == "profile_correction",
            Application.status.in_(active_statuses),
            Application.form_data["field_name"].as_string() == field_name,
        )
        .limit(1)
    )
    if duplicate is not None:
        raise api_error(
            409,
            "duplicate_profile_correction",
            "An active correction request already exists for this field.",
        )
    return {
        **form_data,
        "field_name": field_name,
        "original_value": "" if original is None else str(original),
        "proposed_value": proposed,
        "reason": reason,
    }


def find_accessible_application(
    db: Session, public_id: str, auth: AuthContext
) -> Application:
    application = _load_application(db, public_id=public_id)
    if application is None or not can_access_application(application, auth):
        raise api_error(404, "application_not_found", "Application not found.")
    return application


def create_application(
    db: Session, auth: AuthContext, application_type: str, form_data: dict[str, Any]
) -> Application:
    request_type, version, department = resolve_request_submission(
        db, application_type, auth.user.department_id
    )
    try:
        normalized_data = validate_dynamic_form(request_type, form_data)
    except ValueError as exc:
        raise api_error(422, "invalid_application", str(exc)) from exc
    if application_type == "profile_correction":
        normalized_data = _prepare_profile_correction(
            db, auth.user, normalized_data
        )

    application = Application(
        public_id=secrets.token_hex(16),
        student_id=auth.user.id,
        department_id=department.id,
        application_type=application_type,
        request_type_version_id=version.id,
        status="submitted",
        form_data=normalized_data,
    )
    db.add(application)
    try:
        db.flush()
        db.add(
            ApplicationStatusHistory(
                application_id=application.id,
                actor_user_id=auth.user.id,
                event_type="submitted",
                from_status=None,
                to_status="submitted",
                remarks=None,
            )
        )
        record_audit_event(
            db,
            actor_user_id=auth.user.id,
            event_type="application_submitted",
            entity_type="application",
            entity_id=application.public_id,
            outcome="success",
            metadata={
                "application_type": application.application_type,
                "department_id": department.id,
                "department_code": department.code,
                "status": "submitted",
            },
        )
        if application_type == "profile_correction":
            record_audit_event(
                db,
                actor_user_id=auth.user.id,
                event_type="profile_correction_requested",
                entity_type="user",
                entity_id=str(auth.user.id),
                outcome="success",
                metadata={
                    "application_public_id": application.public_id,
                    "field_name": normalized_data["field_name"],
                },
            )
        notify_application_submitted(
            db,
            application=application,
            student=auth.user,
            department=department,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return _load_application(db, application_id=application.id)


def list_student_applications(
    db: Session,
    user_id: int,
    status: str | None,
    application_type: str | None,
    page: int,
    page_size: int,
) -> tuple[list[Application], int]:
    filters = [Application.student_id == user_id]
    _append_common_filters(filters, status=status, application_type=application_type)
    return _paginate_applications(
        db, filters, page, page_size, include_certificate=True
    )


def list_reviewer_applications(
    db: Session,
    department_id: int,
    status: str | None,
    application_type: str | None,
    page: int,
    page_size: int,
) -> tuple[list[Application], int]:
    filters = [Application.department_id == department_id]
    _append_common_filters(filters, status=status, application_type=application_type)
    return _paginate_applications(
        db, filters, page, page_size, include_certificate=False
    )


def list_admin_applications(
    db: Session,
    status: str | None,
    application_type: str | None,
    department_id: int | None,
    start_date: date | None,
    end_date: date | None,
    page: int,
    page_size: int,
) -> tuple[list[Application], int]:
    filters: list[Any] = []
    _append_common_filters(filters, status=status, application_type=application_type)
    if department_id:
        filters.append(Application.department_id == department_id)
    if start_date:
        filters.append(
            Application.created_at
            >= datetime.combine(start_date, time.min, timezone.utc)
        )
    if end_date:
        filters.append(
            Application.created_at
            < datetime.combine(end_date + timedelta(days=1), time.min, timezone.utc)
        )
    return _paginate_applications(
        db, filters, page, page_size, include_certificate=True
    )


def start_review(
    db: Session, auth: AuthContext, public_id: str, remarks: str | None
) -> Application:
    now = utc_now()
    result = db.execute(
        update(Application)
        .where(
            Application.public_id == public_id,
            Application.department_id == auth.user.department_id,
            Application.status == "submitted",
        )
        .values(status="under_review", updated_at=now)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        _raise_missing_or_conflict(db, public_id, auth.user.department_id)
    application = db.scalar(
        select(Application)
        .options(joinedload(Application.department))
        .where(Application.public_id == public_id)
    )
    if application is None:
        db.rollback()
        raise api_error(404, "application_not_found", "Application not found.")
    try:
        db.add(
            ApplicationStatusHistory(
                application_id=application.id,
                actor_user_id=auth.user.id,
                event_type="review_started",
                from_status="submitted",
                to_status="under_review",
                remarks=remarks,
            )
        )
        record_audit_event(
            db,
            actor_user_id=auth.user.id,
            event_type="application_review_started",
            entity_type="application",
            entity_id=application.public_id,
            outcome="success",
            metadata={
                "application_type": application.application_type,
                "department_id": application.department_id,
                "department_code": application.department.code
                if application.department
                else None,
                "from_status": "submitted",
                "to_status": "under_review",
                "has_remarks": bool(remarks),
            },
        )
        notify_review_started(
            db,
            application=application,
            actor_user_id=auth.user.id,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return _load_application(db, application_id=application.id)


def add_reviewer_note(
    db: Session,
    auth: AuthContext,
    public_id: str,
    remarks: str,
    recommendation: str | None,
) -> ApplicationStatusHistory:
    now = utc_now()
    result = db.execute(
        update(Application)
        .where(
            Application.public_id == public_id,
            Application.department_id == auth.user.department_id,
            Application.status == "under_review",
        )
        .values(updated_at=now)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        _raise_missing_or_conflict(db, public_id, auth.user.department_id)
    application = db.scalar(
        select(Application)
        .options(joinedload(Application.department))
        .where(Application.public_id == public_id)
    )
    if application is None:
        db.rollback()
        raise api_error(404, "application_not_found", "Application not found.")
    event_type = recommendation or "review_note"
    event = ApplicationStatusHistory(
        application_id=application.id,
        actor_user_id=auth.user.id,
        event_type=event_type,
        from_status="under_review",
        to_status="under_review",
        remarks=remarks,
    )
    try:
        db.add(event)
        db.flush()
        record_audit_event(
            db,
            actor_user_id=auth.user.id,
            event_type=(
                "application_recommendation_added"
                if recommendation
                else "application_review_note"
            ),
            entity_type="application",
            entity_id=application.public_id,
            outcome="success",
            metadata={
                "application_type": application.application_type,
                "department_id": application.department_id,
                "department_code": application.department.code
                if application.department
                else None,
                "event_type": event_type,
                "recommendation": recommendation,
                "has_remarks": bool(remarks),
            },
        )
        notify_reviewer_note_added(
            db,
            application=application,
            history_event=event,
            actor_user_id=auth.user.id,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(event)
    return event


def _apply_profile_correction(
    db: Session,
    application: Application,
    actor_user_id: int,
) -> bool:
    if application.application_type != "profile_correction":
        return False
    field_name = str(application.form_data.get("field_name", "")).strip()
    proposed = str(application.form_data.get("proposed_value", "")).strip()
    if field_name not in _PROFILE_CORRECTION_FIELDS or not proposed:
        raise api_error(
            422,
            "invalid_profile_correction",
            "The profile correction snapshot is incomplete.",
        )
    student = application.student
    if student is None:
        raise RuntimeError("Profile correction application has no student.")
    if field_name == "admission_year":
        try:
            value: Any = int(proposed)
        except ValueError as exc:
            raise api_error(422, "invalid_profile_correction", "Invalid admission year.") from exc
    elif field_name == "student_number":
        value = proposed.upper()
        existing = db.scalar(
            select(User.id).where(
                User.student_number == value,
                User.id != student.id,
            )
        )
        if existing is not None:
            raise api_error(409, "student_number_in_use", "That student number is already used.")
    else:
        value = proposed
    setattr(student, field_name, value)
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        event_type="profile_correction_approved",
        entity_type="user",
        entity_id=str(student.id),
        outcome="success",
        metadata={
            "application_public_id": application.public_id,
            "field_name": field_name,
        },
    )
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        event_type="profile_information_updated",
        entity_type="user",
        entity_id=str(student.id),
        outcome="success",
        metadata={
            "application_public_id": application.public_id,
            "changed_fields": [field_name],
        },
    )
    return True


def decide_application(
    db: Session, auth: AuthContext, public_id: str, decision: str, remarks: str | None
) -> tuple[Application, Certificate | None]:
    if decision == "reject" and not remarks:
        raise api_error(
            422, "rejection_reason_required", "A rejection reason is required."
        )
    target_status = "approved" if decision == "approve" else "rejected"

    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    result = db.execute(
        update(Application)
        .where(
            Application.public_id == public_id,
            Application.status.in_(("submitted", "under_review")),
            Application.student_id != auth.user.id,
        )
        .values(status=target_status, updated_at=utc_now())
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        application = db.scalar(
            select(Application).where(Application.public_id == public_id)
        )
        if application is None:
            raise api_error(404, "application_not_found", "Application not found.")
        if application.student_id == auth.user.id:
            raise api_error(
                403, "self_decision_forbidden", "You cannot decide your own application."
            )
        raise api_error(
            409,
            "application_already_decided",
            "Application is no longer awaiting a decision.",
        )

    application = db.scalar(
        select(Application)
        .options(joinedload(Application.department), joinedload(Application.student))
        .where(Application.public_id == public_id)
    )
    if application is None:
        db.rollback()
        raise api_error(404, "application_not_found", "Application not found.")
    previous_history = db.scalar(
        select(ApplicationStatusHistory)
        .where(ApplicationStatusHistory.application_id == application.id)
        .order_by(ApplicationStatusHistory.id.desc())
        .limit(1)
    )
    if previous_history is None:
        db.rollback()
        raise RuntimeError("Application is missing its initial status history")
    try:
        db.add(
            ApplicationStatusHistory(
                application_id=application.id,
                actor_user_id=auth.user.id,
                event_type=target_status,
                from_status=previous_history.to_status,
                to_status=target_status,
                remarks=remarks,
            )
        )
        if decision == "approve":
            _apply_profile_correction(db, application, auth.user.id)
        certificate = None
        if (
            decision == "approve"
            and application.application_type == "character_certificate"
        ):
            certificate = build_certificate_record(application.id, auth.user.id)
            db.add(certificate)
            db.flush()

        record_audit_event(
            db,
            actor_user_id=auth.user.id,
            event_type=f"application_{target_status}",
            entity_type="application",
            entity_id=application.public_id,
            outcome="success",
            metadata={
                "application_type": application.application_type,
                "department_id": application.department_id,
                "department_code": application.department.code
                if application.department
                else None,
                "from_status": previous_history.to_status,
                "to_status": target_status,
                "has_remarks": bool(remarks),
            },
        )
        if application.application_type == "profile_correction":
            if decision == "reject":
                record_audit_event(
                    db,
                    actor_user_id=auth.user.id,
                    event_type="profile_correction_rejected",
                    entity_type="user",
                    entity_id=str(application.student_id),
                    outcome="success",
                    metadata={
                        "application_public_id": application.public_id,
                        "field_name": application.form_data.get("field_name"),
                    },
                )
        if certificate is not None:
            record_audit_event(
                db,
                actor_user_id=auth.user.id,
                event_type="certificate_generated",
                entity_type="certificate",
                entity_id=certificate.certificate_number,
                outcome="success",
                metadata={
                    "application_public_id": application.public_id,
                    "certificate_number": certificate.certificate_number,
                    "is_demo": True,
                },
            )
        notify_application_decided(
            db,
            application=application,
            decision_status=target_status,
            certificate=certificate,
            actor_user_id=auth.user.id,
        )
        if decision == "approve" and application.application_type == "profile_correction":
            create_notification(
                db,
                recipient_user_id=application.student_id,
                notification_type="profile_correction_approved",
                title="Profile correction approved",
                message=(
                    f"Profile correction request {application.public_id} was approved "
                    "and the approved profile field was updated."
                ),
                related_application_id=application.id,
                internal_link=f"/applications/{application.public_id}",
                dedupe_key=f"app:{application.id}:profile_correction:approved",
            )
        if decision == "reject" and application.application_type == "profile_correction":
            create_notification(
                db,
                recipient_user_id=application.student_id,
                notification_type="profile_correction_rejected",
                title="Profile correction rejected",
                message=f"Profile correction request {application.public_id} was rejected.",
                related_application_id=application.id,
                internal_link=f"/applications/{application.public_id}",
                dedupe_key=f"app:{application.id}:profile_correction:rejected",
            )
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(application)
    if certificate is not None:
        db.refresh(certificate)
    return _load_application(db, application_id=application.id), certificate


def request_information(
    db: Session,
    auth: AuthContext,
    public_id: str,
    message: str,
) -> Application:
    application = db.scalar(
        select(Application)
        .options(joinedload(Application.department), joinedload(Application.student))
        .where(Application.public_id == public_id)
    )
    if application is None or application.department_id != auth.user.department_id:
        raise api_error(404, "application_not_found", "Application not found.")
    if application.status not in {"submitted", "under_review"}:
        raise api_error(409, "invalid_application_state", "Additional information cannot be requested in this state.")
    previous = application.status
    application.status = "information_requested"
    application.information_request_message = message
    application.response_data = None
    application.updated_at = utc_now()
    try:
        db.add(ApplicationStatusHistory(
            application_id=application.id,
            actor_user_id=auth.user.id,
            event_type="information_requested",
            from_status=previous,
            to_status="information_requested",
            remarks=message,
        ))
        record_audit_event(
            db,
            actor_user_id=auth.user.id,
            event_type="application_information_requested",
            entity_type="application",
            entity_id=application.public_id,
            outcome="success",
            metadata={"from_status": previous, "to_status": "information_requested", "has_remarks": True},
        )
        from app.services.notification_service import create_notification
        create_notification(
            db,
            recipient_user_id=application.student_id,
            notification_type="application_information_requested",
            title="Additional information requested",
            message=f"A reviewer requested additional information for request {application.public_id}.",
            related_application_id=application.id,
            internal_link=f"/applications/{application.public_id}",
            dedupe_key=f"app:{application.id}:information_requested",
        )
        db.commit()
        return _load_application(db, application_id=application.id)
    except Exception:
        db.rollback()
        raise


def respond_to_information_request(
    db: Session,
    auth: AuthContext,
    public_id: str,
    response_data: dict[str, Any],
) -> Application:
    application = db.scalar(
        select(Application)
        .options(joinedload(Application.request_type_version))
        .where(Application.public_id == public_id)
    )
    if application is None or application.student_id != auth.user.id:
        raise api_error(404, "application_not_found", "Application not found.")
    if application.status != "information_requested":
        raise api_error(409, "invalid_application_state", "This request is not awaiting student information.")
    if application.request_type_version is None:
        raise api_error(409, "snapshot_missing", "The historical request configuration is unavailable.")
    from app.services.workflow_service import validate_dynamic_form
    combined = dict(application.form_data)
    combined.update(response_data)
    # Validate against the historical snapshot through a lightweight compatibility view.
    snapshot_type = type("SnapshotRequestType", (), {"form_fields": application.request_type_version.form_fields})()
    normalized = validate_dynamic_form(snapshot_type, combined)
    application.form_data = normalized
    application.response_data = response_data
    application.status = "under_review"
    application.information_request_message = None
    application.updated_at = utc_now()
    try:
        db.add(ApplicationStatusHistory(
            application_id=application.id,
            actor_user_id=auth.user.id,
            event_type="information_response",
            from_status="information_requested",
            to_status="under_review",
            remarks=None,
        ))
        record_audit_event(
            db,
            actor_user_id=auth.user.id,
            event_type="application_information_response",
            entity_type="application",
            entity_id=application.public_id,
            outcome="success",
            metadata={"from_status": "information_requested", "to_status": "under_review"},
        )
        from app.services.notification_service import create_notification
        for reviewer_id in _active_department_reviewer_ids(db, application.department_id):
            create_notification(
                db,
                recipient_user_id=reviewer_id,
                notification_type="application_information_response",
                title="Student response submitted",
                message=f"The student responded to an information request for {application.public_id}.",
                related_application_id=application.id,
                internal_link=f"/applications/{application.public_id}",
                dedupe_key=f"app:{application.id}:information_response",
            )
        db.commit()
        return _load_application(db, application_id=application.id)
    except Exception:
        db.rollback()
        raise


def _active_department_reviewer_ids(db: Session, department_id: int) -> list[int]:
    return list(dict.fromkeys(
        db.scalars(
            select(User.id).where(
                User.role == "reviewer",
                User.department_id == department_id,
                User.is_active.is_(True),
            )
        ).all()
    ))


def _append_common_filters(
    filters: list[Any], *, status: str | None, application_type: str | None
) -> None:
    if status:
        filters.append(Application.status == status)
    if application_type:
        filters.append(Application.application_type == application_type)


def _paginate_applications(
    db: Session,
    filters: list[Any],
    page: int,
    page_size: int,
    *,
    include_certificate: bool,
) -> tuple[list[Application], int]:
    total = (
        db.scalar(select(func.count()).select_from(Application).where(*filters)) or 0
    )
    load_options = [joinedload(Application.department), joinedload(Application.student)]
    if include_certificate:
        load_options.append(joinedload(Application.certificate))
    items = (
        db.scalars(
            select(Application)
            .options(*load_options)
            .where(*filters)
            .order_by(Application.created_at.desc(), Application.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return items, total


def _raise_missing_or_conflict(
    db: Session, public_id: str, department_id: int | None
) -> None:
    application = db.scalar(
        select(Application).where(Application.public_id == public_id)
    )
    if application is None or application.department_id != department_id:
        raise api_error(404, "application_not_found", "Application not found.")
    raise api_error(
        409,
        "invalid_application_state",
        "Application is not in the required state.",
    )


def _load_application(
    db: Session, *, application_id: int | None = None, public_id: str | None = None
) -> Application | None:
    query = select(Application).options(*_APPLICATION_DETAIL_OPTIONS)
    if application_id is not None:
        query = query.where(Application.id == application_id)
    elif public_id is not None:
        query = query.where(Application.public_id == public_id)
    else:
        raise ValueError("application_id or public_id is required")
    return db.scalar(query)
