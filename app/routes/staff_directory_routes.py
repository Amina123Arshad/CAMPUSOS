from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth import AuthContext, get_auth_context, require_csrf, require_roles
from app.database import get_db
from app.schemas import StaffDirectoryCreate, StaffDirectoryUpdate
from app.services.department_service import list_departments
from app.services.staff_directory_service import (
    create_staff_directory_entry,
    department_overview,
    list_staff_directory,
    update_staff_directory_entry,
)

router = APIRouter(prefix="/staff-directory", tags=["faculty-and-department-operations"])


def _staff_data(entry):
    return {
        "id": entry.id,
        "user_id": entry.user_id,
        "department_id": entry.department_id,
        "display_name": entry.display_name,
        "designation": entry.designation,
        "category": entry.category,
        "office_location": entry.office_location,
        "public_email": entry.public_email,
        "public_phone": entry.public_phone,
        "is_active": entry.is_active,
        "is_synthetic": (
            str(entry.public_email or "").lower().endswith(".invalid")
            or "synthetic" in str(entry.designation or "").lower()
        ),
        "created_at": entry.created_at.isoformat(),
        "updated_at": entry.updated_at.isoformat(),
    }


@router.get("")
def get_staff_directory(
    query: str | None = None,
    department_id: int | None = Query(default=None, gt=0),
    designation: str | None = None,
    category: str | None = None,
    active_only: bool = True,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    is_admin = auth.user.role == "administrator"
    if auth.user.role == "reviewer":
        department_id = auth.user.department_id
    elif auth.user.role == "student":
        department_id = auth.user.department_id
    items, total = list_staff_directory(
        db,
        query=query,
        department_id=department_id,
        designation=designation,
        category=category,
        is_active=True if not is_admin or active_only else None,
        page=page,
        page_size=page_size,
    )
    return {
        "items": [_staff_data(item) for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", status_code=201)
def create_directory_entry(
    payload: StaffDirectoryCreate,
    auth: AuthContext = Depends(require_csrf),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    entry = create_staff_directory_entry(
        db,
        actor_user_id=auth.user.id,
        values=payload.model_dump(),
    )
    return _staff_data(entry)


@router.patch("/{entry_id}")
def update_directory_entry(
    entry_id: int,
    payload: StaffDirectoryUpdate,
    auth: AuthContext = Depends(require_csrf),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    entry = update_staff_directory_entry(
        db,
        entry_id=entry_id,
        actor_user_id=auth.user.id,
        values=payload.model_dump(exclude_unset=True),
    )
    return _staff_data(entry)
