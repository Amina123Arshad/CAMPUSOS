from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import api_error
from app.models import Application, Department, StaffDirectoryEntry, User
from app.services.audit_service import record_audit_event


def list_staff_directory(
    db: Session,
    *,
    query: str | None,
    department_id: int | None,
    designation: str | None,
    category: str | None,
    is_active: bool | None,
    page: int,
    page_size: int,
) -> tuple[list[StaffDirectoryEntry], int]:
    filters = []
    if query:
        search = f"%{query.strip()}%"
        filters.append(
            (StaffDirectoryEntry.display_name.ilike(search))
            | (StaffDirectoryEntry.designation.ilike(search))
        )
    if department_id is not None:
        filters.append(StaffDirectoryEntry.department_id == department_id)
    if designation:
        filters.append(StaffDirectoryEntry.designation.ilike(f"%{designation.strip()}%"))
    if category:
        filters.append(StaffDirectoryEntry.category == category)
    if is_active is not None:
        filters.append(StaffDirectoryEntry.is_active.is_(is_active))
    total = db.scalar(select(func.count()).select_from(StaffDirectoryEntry).where(*filters)) or 0
    items = db.scalars(
        select(StaffDirectoryEntry)
        .where(*filters)
        .order_by(StaffDirectoryEntry.display_name, StaffDirectoryEntry.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return items, int(total)


def create_staff_directory_entry(
    db: Session,
    *,
    actor_user_id: int,
    values: dict,
) -> StaffDirectoryEntry:
    department = db.get(Department, values["department_id"])
    if department is None or not department.is_active:
        raise api_error(422, "invalid_department", "Department is invalid or inactive.")
    user_id = values.get("user_id")
    if user_id is not None:
        user = db.get(User, user_id)
        if user is None:
            raise api_error(422, "invalid_user", "Linked user does not exist.")
        if db.scalar(select(StaffDirectoryEntry.id).where(StaffDirectoryEntry.user_id == user_id)):
            raise api_error(409, "staff_directory_user_exists", "This user is already linked.")
    entry = StaffDirectoryEntry(
        user_id=user_id,
        department_id=values["department_id"],
        display_name=values["display_name"],
        designation=values.get("designation"),
        category=values["category"],
        office_location=values.get("office_location"),
        public_email=values.get("public_email"),
        public_phone=values.get("public_phone"),
        is_active=values.get("is_active", True),
    )
    try:
        db.add(entry)
        db.flush()
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            event_type="staff_directory_created",
            entity_type="staff_directory",
            entity_id=str(entry.id),
            outcome="success",
            metadata={
                "department_id": entry.department_id,
                "category": entry.category,
                "is_active": entry.is_active,
            },
        )
        db.commit()
        db.refresh(entry)
        return entry
    except IntegrityError as exc:
        db.rollback()
        raise api_error(409, "staff_directory_conflict", "Directory entry conflicts with existing data.") from exc
    except Exception:
        db.rollback()
        raise


def update_staff_directory_entry(
    db: Session,
    *,
    entry_id: int,
    actor_user_id: int,
    values: dict,
) -> StaffDirectoryEntry:
    entry = db.get(StaffDirectoryEntry, entry_id)
    if entry is None:
        raise api_error(404, "staff_directory_not_found", "Directory entry not found.")
    if "department_id" in values and values["department_id"] is not None:
        department = db.get(Department, values["department_id"])
        if department is None or not department.is_active:
            raise api_error(422, "invalid_department", "Department is invalid or inactive.")
    if "user_id" in values and values["user_id"] is not None:
        user_id = values["user_id"]
        user = db.get(User, user_id)
        if user is None:
            raise api_error(422, "invalid_user", "Linked user does not exist.")
        duplicate = db.scalar(
            select(StaffDirectoryEntry.id).where(
                StaffDirectoryEntry.user_id == user_id,
                StaffDirectoryEntry.id != entry.id,
            )
        )
        if duplicate is not None:
            raise api_error(409, "staff_directory_user_exists", "This user is already linked.")
    changed_fields = []
    for key, value in values.items():
        if value is None:
            continue
        if getattr(entry, key) != value:
            setattr(entry, key, value)
            changed_fields.append(key)
    try:
        db.flush()
        if changed_fields:
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                event_type="staff_directory_updated",
                entity_type="staff_directory",
                entity_id=str(entry.id),
                outcome="success",
                metadata={
                    "department_id": entry.department_id,
                    "changed_fields": changed_fields,
                    "is_active": entry.is_active,
                },
            )
        db.commit()
        db.refresh(entry)
        return entry
    except IntegrityError as exc:
        db.rollback()
        raise api_error(409, "staff_directory_conflict", "Directory entry conflicts with existing data.") from exc
    except Exception:
        db.rollback()
        raise


def department_overview(db: Session, department_id: int) -> dict:
    department = db.get(Department, department_id)
    if department is None:
        raise api_error(404, "department_not_found", "Department not found.")
    student_count = db.scalar(
        select(func.count()).select_from(User).where(
            User.department_id == department_id,
            User.role == "student",
            User.is_active.is_(True),
        )
    ) or 0
    reviewer_count = db.scalar(
        select(func.count()).select_from(User).where(
            User.department_id == department_id,
            User.role == "reviewer",
            User.is_active.is_(True),
        )
    ) or 0
    status_rows = db.execute(
        select(Application.status, func.count(Application.id))
        .where(Application.department_id == department_id)
        .group_by(Application.status)
    ).all()
    application_statuses = {status: int(count) for status, count in status_rows}
    active_directory_count = db.scalar(
        select(func.count()).select_from(StaffDirectoryEntry).where(
            StaffDirectoryEntry.department_id == department_id,
            StaffDirectoryEntry.is_active.is_(True),
        )
    ) or 0
    pending_count = (
        application_statuses.get("submitted", 0)
        + application_statuses.get("under_review", 0)
        + application_statuses.get("information_requested", 0)
    )
    return {
        "department": department,
        "student_count": int(student_count),
        "reviewer_count": int(reviewer_count),
        "application_statuses": application_statuses,
        "pending_count": int(pending_count),
        "active_directory_count": int(active_directory_count),
    }
