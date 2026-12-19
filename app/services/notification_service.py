from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.auth import api_error
from app.models import (
    Application,
    ApplicationStatusHistory,
    Certificate,
    Department,
    Notification,
    User,
    utc_now,
)

_SAFE_INTERNAL_LINK_RE = re.compile(r"^/[a-zA-Z0-9/_-]*$")
_APPLICATION_TYPE_LABELS = {
    "character_certificate": "character certificate",
    "leave": "leave",
    "document_request": "document",
}


def validate_internal_link(link: str | None) -> str | None:
    """Ensure notification internal links are strictly safe relative app paths."""
    if link is None:
        return None
    normalized = link.strip()
    if not normalized:
        return None
    if (
        len(normalized) > 255
        or normalized.startswith("//")
        or not _SAFE_INTERNAL_LINK_RE.fullmatch(normalized)
    ):
        raise ValueError("Notification internal_link must be a safe relative path.")
    return normalized


def _clean_text(value: str, max_length: int) -> str:
    cleaned = "".join(ch if ord(ch) >= 32 else " " for ch in str(value)).strip()
    if not cleaned:
        raise ValueError("Notification text cannot be blank.")
    return cleaned[:max_length]


def _application_type_label(application_type: str) -> str:
    return _APPLICATION_TYPE_LABELS.get(
        application_type, application_type.replace("_", " ")
    )


def _has_pending_or_existing_dedupe(
    db: Session, recipient_user_id: int, dedupe_key: str
) -> bool:
    for item in db.new:
        if (
            isinstance(item, Notification)
            and item.recipient_user_id == recipient_user_id
            and item.dedupe_key == dedupe_key
        ):
            return True
    existing = db.scalar(
        select(Notification.id)
        .where(
            Notification.recipient_user_id == recipient_user_id,
            Notification.dedupe_key == dedupe_key,
        )
        .limit(1)
    )
    return existing is not None


def create_notification(
    db: Session,
    *,
    recipient_user_id: int,
    notification_type: str,
    title: str,
    message: str,
    related_application_id: int | None = None,
    internal_link: str | None = None,
    dedupe_key: str | None = None,
) -> Notification | None:
    """Stage a persistent user notification in the caller's active transaction."""
    safe_link = validate_internal_link(internal_link)
    normalized_type = _clean_text(notification_type, 64)
    normalized_title = _clean_text(title, 160)
    normalized_message = _clean_text(message, 2000)
    normalized_dedupe = dedupe_key.strip()[:128] if dedupe_key else None

    if normalized_dedupe and _has_pending_or_existing_dedupe(
        db, recipient_user_id, normalized_dedupe
    ):
        return None

    record = Notification(
        recipient_user_id=recipient_user_id,
        notification_type=normalized_type,
        title=normalized_title,
        message=normalized_message,
        related_application_id=related_application_id,
        internal_link=safe_link,
        dedupe_key=normalized_dedupe,
        is_read=False,
        read_at=None,
    )
    db.add(record)
    return record


def _active_department_reviewer_ids(db: Session, department_id: int) -> list[int]:
    return list(
        dict.fromkeys(
            db.scalars(
                select(User.id).where(
                    User.role == "reviewer",
                    User.department_id == department_id,
                    User.is_active.is_(True),
                )
            ).all()
        )
    )


def _active_administrator_ids(db: Session) -> list[int]:
    return list(
        dict.fromkeys(
            db.scalars(
                select(User.id).where(
                    User.role == "administrator",
                    User.is_active.is_(True),
                )
            ).all()
        )
    )


def notify_application_submitted(
    db: Session,
    *,
    application: Application,
    student: User,
    department: Department,
) -> None:
    """Notify the submitting student and department reviewers (or admins if unstaffed)."""
    link = f"/applications/{application.public_id}"
    type_label = _application_type_label(application.application_type)

    create_notification(
        db,
        recipient_user_id=student.id,
        notification_type="application_submitted",
        title="Application submitted",
        message=(
            f"Your {type_label} request ({application.public_id}) has been "
            f"submitted to {department.name} for review."
        ),
        related_application_id=application.id,
        internal_link=link,
        dedupe_key=f"app:{application.id}:submitted:student",
    )

    reviewer_ids = [
        uid for uid in _active_department_reviewer_ids(db, department.id) if uid != student.id
    ]
    if reviewer_ids:
        for reviewer_id in reviewer_ids:
            create_notification(
                db,
                recipient_user_id=reviewer_id,
                notification_type="application_submitted",
                title="New application in department queue",
                message=(
                    f"A new {type_label} request ({application.public_id}) from "
                    f"{student.full_name} is awaiting review in {department.name}."
                ),
                related_application_id=application.id,
                internal_link=link,
                dedupe_key=f"app:{application.id}:submitted:reviewer:{reviewer_id}",
            )
        return

    # Only escalate to administrators on submission when the department has no active reviewers.
    for admin_id in _active_administrator_ids(db):
        if admin_id == student.id:
            continue
        create_notification(
            db,
            recipient_user_id=admin_id,
            notification_type="application_attention_required",
            title="Application requires attention",
            message=(
                f"A {type_label} request ({application.public_id}) was submitted to "
                f"{department.name}, which currently has no active reviewers."
            ),
            related_application_id=application.id,
            internal_link=link,
            dedupe_key=f"app:{application.id}:submitted:no_reviewer:{admin_id}",
        )


def notify_review_started(
    db: Session,
    *,
    application: Application,
    actor_user_id: int,
) -> None:
    """Notify the owning student when department review begins."""
    if application.student_id == actor_user_id:
        return
    type_label = _application_type_label(application.application_type)
    create_notification(
        db,
        recipient_user_id=application.student_id,
        notification_type="application_review_started",
        title="Application review started",
        message=(
            f"A department reviewer has started reviewing your {type_label} "
            f"request ({application.public_id})."
        ),
        related_application_id=application.id,
        internal_link=f"/applications/{application.public_id}",
        dedupe_key=f"app:{application.id}:review_started",
    )


def notify_reviewer_note_added(
    db: Session,
    *,
    application: Application,
    history_event: ApplicationStatusHistory,
    actor_user_id: int,
) -> None:
    """Notify the student of review notes and escalate recommendations to administrators."""
    link = f"/applications/{application.public_id}"
    type_label = _application_type_label(application.application_type)
    is_recommendation = history_event.event_type in {
        "recommend_approval",
        "recommend_rejection",
    }

    if application.student_id != actor_user_id:
        if is_recommendation:
            recommendation_label = (
                "approval"
                if history_event.event_type == "recommend_approval"
                else "rejection"
            )
            title = "Reviewer recommendation added"
            message = (
                f"A department reviewer recommended {recommendation_label} for your "
                f"{type_label} request ({application.public_id})."
            )
            notification_type = "application_recommendation"
        else:
            title = "Review note added"
            message = (
                f"A department reviewer added a note to your {type_label} "
                f"request ({application.public_id})."
            )
            notification_type = "application_review_note"

        create_notification(
            db,
            recipient_user_id=application.student_id,
            notification_type=notification_type,
            title=title,
            message=message,
            related_application_id=application.id,
            internal_link=link,
            dedupe_key=f"app:{application.id}:history:{history_event.id}:student",
        )

    if is_recommendation:
        recommendation_label = (
            "approval"
            if history_event.event_type == "recommend_approval"
            else "rejection"
        )
        for admin_id in _active_administrator_ids(db):
            if admin_id in {actor_user_id, application.student_id}:
                continue
            create_notification(
                db,
                recipient_user_id=admin_id,
                notification_type="application_ready_for_decision",
                title="Application ready for administrative decision",
                message=(
                    f"A reviewer recommended {recommendation_label} for "
                    f"{type_label} request ({application.public_id})."
                ),
                related_application_id=application.id,
                internal_link=link,
                dedupe_key=f"app:{application.id}:history:{history_event.id}:admin:{admin_id}",
            )


def notify_application_decided(
    db: Session,
    *,
    application: Application,
    decision_status: str,
    certificate: Certificate | None,
    actor_user_id: int,
) -> None:
    """Notify the student (plus certificate notice if issued) and department reviewers."""
    link = f"/applications/{application.public_id}"
    type_label = _application_type_label(application.application_type)

    if application.student_id != actor_user_id:
        create_notification(
            db,
            recipient_user_id=application.student_id,
            notification_type=f"application_{decision_status}",
            title=f"Application {decision_status}",
            message=(
                f"Your {type_label} request ({application.public_id}) has been "
                f"{decision_status}."
            ),
            related_application_id=application.id,
            internal_link=link,
            dedupe_key=f"app:{application.id}:decision:{decision_status}:student",
        )
        if certificate is not None:
            create_notification(
                db,
                recipient_user_id=application.student_id,
                notification_type="certificate_available",
                title="Certificate available",
                message=(
                    f"Demonstration certificate {certificate.certificate_number} is "
                    f"now available for request ({application.public_id})."
                ),
                related_application_id=application.id,
                internal_link=link,
                dedupe_key=f"cert:{certificate.id}:available:student",
            )

    department_name = (
        application.department.name if application.department else "your department"
    )
    for reviewer_id in _active_department_reviewer_ids(db, application.department_id):
        if reviewer_id in {actor_user_id, application.student_id}:
            continue
        create_notification(
            db,
            recipient_user_id=reviewer_id,
            notification_type="application_decision_update",
            title=f"Application {decision_status}",
            message=(
                f"The {type_label} request ({application.public_id}) in "
                f"{department_name} was {decision_status} by an administrator."
            ),
            related_application_id=application.id,
            internal_link=link,
            dedupe_key=f"app:{application.id}:decision:{decision_status}:reviewer:{reviewer_id}",
        )


def notify_department_updated(
    db: Session,
    *,
    department: Department,
    changed_fields: list[str],
    actor_user_id: int | None,
) -> None:
    """Notify department reviewers when their department's status or name changes."""
    if not changed_fields:
        return
    if "is_active" in changed_fields:
        state_word = "activated" if department.is_active else "deactivated"
        message = (
            f"Department {department.name} ({department.code}) was {state_word} "
            f"by an administrator."
        )
    else:
        message = (
            f"Department details for {department.name} ({department.code}) were "
            f"updated by an administrator."
        )

    for reviewer_id in _active_department_reviewer_ids(db, department.id):
        if actor_user_id is not None and reviewer_id == actor_user_id:
            continue
        create_notification(
            db,
            recipient_user_id=reviewer_id,
            notification_type="department_updated",
            title="Department updated",
            message=message,
            related_application_id=None,
            internal_link="/",
        )


def get_unread_notification_count(db: Session, *, user_id: int) -> int:
    """Count unread notifications strictly scoped to the given user."""
    count = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(
            Notification.recipient_user_id == user_id,
            Notification.is_read.is_(False),
        )
    )
    return int(count or 0)


def list_user_notifications(
    db: Session,
    *,
    user_id: int,
    unread_only: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Notification], int, int]:
    """Return newest-first paginated notifications and unread count for one user."""
    filters: list[Any] = [Notification.recipient_user_id == user_id]
    if unread_only:
        filters.append(Notification.is_read.is_(False))

    total = db.scalar(select(func.count()).select_from(Notification).where(*filters)) or 0
    unread_count = get_unread_notification_count(db, user_id=user_id)
    items = (
        db.scalars(
            select(Notification)
            .options(joinedload(Notification.related_application))
            .where(*filters)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return items, int(total), unread_count


def mark_notification_read(
    db: Session, *, user_id: int, notification_id: int
) -> tuple[Notification, int]:
    """Mark one notification belonging to the user as read."""
    notification = db.scalar(
        select(Notification)
        .options(joinedload(Notification.related_application))
        .where(
            Notification.id == notification_id,
            Notification.recipient_user_id == user_id,
        )
    )
    if notification is None:
        raise api_error(404, "notification_not_found", "Notification not found.")

    if not notification.is_read:
        notification.is_read = True
        notification.read_at = utc_now()
        db.commit()
        db.refresh(notification)

    return notification, get_unread_notification_count(db, user_id=user_id)


def mark_all_notifications_read(db: Session, *, user_id: int) -> int:
    """Mark all unread notifications for the user as read and return updated count."""
    now = utc_now()
    result = db.execute(
        update(Notification)
        .where(
            Notification.recipient_user_id == user_id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True, read_at=now)
    )
    db.commit()
    return int(result.rowcount or 0)
