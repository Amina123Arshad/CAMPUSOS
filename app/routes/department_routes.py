from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth import (
    AuthContext,
    api_error,
    get_optional_auth_context,
    require_csrf,
    require_roles,
)
from app.database import get_db
from app.schemas import DepartmentCreate, DepartmentUpdate
from app.services.department_service import (
    create_department as create_department_record,
    list_departments as list_department_records,
    update_department as update_department_record,
)
from app.services.serializers import department_data
from app.services.staff_directory_service import department_overview

router = APIRouter(prefix="/departments", tags=["departments"])


@router.get("/{department_id}")
def department_detail(
    department_id: int,
    auth: AuthContext | None = Depends(get_optional_auth_context),
    db: Session = Depends(get_db),
):
    if auth is not None:
        if auth.user.role == "student" and auth.user.department_id != department_id:
            raise api_error(404, "department_not_found", "Department not found.")
        if auth.user.role == "reviewer" and auth.user.department_id != department_id:
            raise api_error(404, "department_not_found", "Department not found.")
    elif True:
        raise api_error(401, "authentication_required", "Authentication required.")
    overview = department_overview(db, department_id)
    department = overview["department"]
    return {
        "department": department_data(department),
        "student_count": overview["student_count"],
        "reviewer_count": overview["reviewer_count"],
        "application_statuses": overview["application_statuses"],
        "pending_count": overview["pending_count"],
        "active_directory_count": overview["active_directory_count"],
    }


@router.get("")
def list_departments(
    active_only: bool = True,
    query: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=100),
    auth: AuthContext | None = Depends(get_optional_auth_context),
    db: Session = Depends(get_db),
):
    is_admin = auth is not None and auth.user.role == "administrator"
    departments, total = list_department_records(
        db,
        active_only=active_only,
        is_admin=is_admin,
        search=query,
        page=page,
        page_size=page_size,
    )
    return {
        "items": [department_data(item) for item in departments],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", status_code=201)
def create_department(
    payload: DepartmentCreate,
    auth: AuthContext = Depends(require_csrf),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    department = create_department_record(
        db,
        payload.code,
        payload.name,
        description=payload.description,
        office_location=payload.office_location,
        contact_email=payload.contact_email,
        contact_number=payload.contact_number,
        actor_user_id=auth.user.id,
    )
    return department_data(department)


@router.patch("/{department_id}")
def update_department(
    department_id: int,
    payload: DepartmentUpdate,
    auth: AuthContext = Depends(require_csrf),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    department = update_department_record(
        db,
        department_id,
        payload.name,
        payload.is_active,
        description=payload.description,
        office_location=payload.office_location,
        contact_email=payload.contact_email,
        contact_number=payload.contact_number,
        actor_user_id=auth.user.id,
    )
    return department_data(department)
