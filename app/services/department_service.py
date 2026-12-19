from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import api_error
from app.models import Department
from app.services.audit_service import record_audit_event
from app.services.notification_service import notify_department_updated


def list_departments(
    db: Session, *, active_only: bool, is_admin: bool,
    search: str | None = None,
    page: int = 1,
    page_size: int = 100,
) -> tuple[list[Department], int]:
    """List departments, restricting inactive records to administrators."""
    query = select(Department)
    if active_only or not is_admin:
        query = query.where(Department.is_active.is_(True))
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(
            (Department.name.ilike(pattern))
            | (Department.code.ilike(pattern))
        )
    total = db.scalar(select(func.count()).select_from(Department).where(*query._where_criteria)) or 0
    items = db.scalars(query.order_by(Department.name).offset((page - 1) * page_size).limit(page_size)).all()
    return items, int(total)


def create_department(
    db: Session,
    code: str,
    name: str,
    description: str | None = None,
    office_location: str | None = None,
    contact_email: str | None = None,
    contact_number: str | None = None,
    *,
    actor_user_id: int | None = None,
) -> Department:
    """Create a new department and raise 409 on code/name conflict."""
    department = Department(
        code=code,
        name=name,
        description=description,
        office_location=office_location,
        contact_email=contact_email,
        contact_number=contact_number,
    )
    db.add(department)
    try:
        db.flush()
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            event_type="department_created",
            entity_type="department",
            entity_id=str(department.id),
            outcome="success",
            metadata={
                "department_code": department.code,
                "is_active": department.is_active,
            },
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise api_error(
            409, "department_conflict", "Department code or name already exists."
        ) from exc
    except Exception:
        db.rollback()
        raise
    db.refresh(department)
    return department


def update_department(
    db: Session,
    department_id: int,
    name: str | None,
    is_active: bool | None,
    description: str | None = None,
    office_location: str | None = None,
    contact_email: str | None = None,
    contact_number: str | None = None,
    *,
    actor_user_id: int | None = None,
) -> Department:
    """Update department name and/or active status."""
    if all(value is None for value in (name, is_active, description, office_location, contact_email, contact_number)):
        raise api_error(
            422, "empty_update", "Provide a department name or active state."
        )
    department = db.get(Department, department_id)
    if department is None:
        raise api_error(404, "department_not_found", "Department not found.")
    changed_fields: list[str] = []
    if name is not None and name != department.name:
        department.name = name
        changed_fields.append("name")
    if is_active is not None and is_active != department.is_active:
        department.is_active = is_active
        changed_fields.append("is_active")
    for field_name, value in (
        ("description", description),
        ("office_location", office_location),
        ("contact_email", contact_email),
        ("contact_number", contact_number),
    ):
        if value is not None and getattr(department, field_name) != value:
            setattr(department, field_name, value)
            changed_fields.append(field_name)
    try:
        db.flush()
        if changed_fields:
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                event_type="department_updated",
                entity_type="department",
                entity_id=str(department.id),
                outcome="success",
                metadata={
                    "department_code": department.code,
                    "changed_fields": changed_fields,
                    "is_active": department.is_active,
                },
            )
            notify_department_updated(
                db,
                department=department,
                changed_fields=changed_fields,
                actor_user_id=actor_user_id,
            )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise api_error(
            409, "department_conflict", "Department name already exists."
        ) from exc
    except Exception:
        db.rollback()
        raise
    db.refresh(department)
    return department
