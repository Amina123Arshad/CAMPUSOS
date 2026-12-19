from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.auth import AuthContext, api_error, require_csrf, require_roles
from app.database import get_db
from app.schemas import (
    AttendanceGroupCreate,
    AttendanceMembershipCreate,
    AttendanceSessionCreate,
    AttendanceRecordUpdate,
)
from app.services.attendance_service import (
    add_attendance_members,
    attendance_department_overview,
    close_attendance_session,
    create_attendance_group,
    create_attendance_session,
    get_session_records,
    list_owned_sessions,
    list_owned_groups,
    list_student_attendance,
    save_attendance_records,
)

router = APIRouter(prefix="/attendance", tags=["attendance"])

ATTENDANCE_TABLES = {
    "attendance_groups",
    "attendance_memberships",
    "attendance_sessions",
    "attendance_records",
    "attendance_record_history",
}


def ensure_attendance_schema(db: Session) -> None:
    table_names = set(inspect(db.bind).get_table_names())
    missing = sorted(ATTENDANCE_TABLES - table_names)
    if missing:
        raise api_error(
            503,
            "attendance_migration_pending",
            "Attendance Management is not yet enabled for this database. "
            "The required database migration is pending.",
        )


def _group_data(group) -> dict:
    return {
        "id": group.id,
        "code": group.code,
        "title": group.title,
        "department_id": group.department_id,
        "is_active": group.is_active,
        "member_count": len(getattr(group, "memberships", []) or []),
    }


@router.get("/groups")
def reviewer_groups(
    auth: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    ensure_attendance_schema(db)
    return {"items": [_group_data(item) for item in list_owned_groups(db, auth)]}


@router.post("/groups", status_code=201)
def reviewer_create_group(
    payload: AttendanceGroupCreate,
    auth: AuthContext = Depends(require_csrf),
    _reviewer: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    ensure_attendance_schema(db)
    group = create_attendance_group(
        db,
        auth,
        payload.code,
        payload.title,
        payload.student_ids,
    )
    return _group_data(group)


@router.post("/groups/{group_id}/members")
def reviewer_add_members(
    group_id: int,
    payload: AttendanceMembershipCreate,
    auth: AuthContext = Depends(require_csrf),
    _reviewer: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    ensure_attendance_schema(db)
    items = add_attendance_members(db, auth, group_id, payload.student_ids)
    return {
        "added": len(items),
        "skipped": len(payload.student_ids) - len(items),
    }


@router.post("/groups/{group_id}/sessions", status_code=201)
def reviewer_create_session(
    group_id: int,
    payload: AttendanceSessionCreate,
    auth: AuthContext = Depends(require_csrf),
    _reviewer: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    ensure_attendance_schema(db)
    session = create_attendance_session(
        db,
        auth,
        group_id,
        payload.title,
        payload.session_date,
    )
    return {
        "id": session.id,
        "title": session.title,
        "session_date": session.session_date.isoformat(),
        "status": session.status,
    }


@router.get("/sessions")
def reviewer_sessions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    ensure_attendance_schema(db)
    return list_owned_sessions(db, auth, page, page_size)


@router.get("/sessions/{session_id}")
def attendance_session_detail(
    session_id: int,
    auth: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    ensure_attendance_schema(db)
    return get_session_records(db, auth, session_id)


@router.put("/sessions/{session_id}/records")
def save_records(
    session_id: int,
    payload: AttendanceRecordUpdate,
    auth: AuthContext = Depends(require_csrf),
    _reviewer: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    ensure_attendance_schema(db)
    session = save_attendance_records(
        db,
        auth,
        session_id,
        payload.records,
        payload.reason,
    )
    return {
        "id": session.id,
        "status": session.status,
        "updated": len(payload.records),
    }


@router.post("/sessions/{session_id}/close")
def close_session(
    session_id: int,
    auth: AuthContext = Depends(require_csrf),
    _reviewer: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    ensure_attendance_schema(db)
    session = close_attendance_session(db, auth, session_id)
    return {
        "id": session.id,
        "status": session.status,
        "closed_at": session.closed_at.isoformat() if session.closed_at else None,
    }


@router.get("/my")
def student_attendance(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthContext = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    ensure_attendance_schema(db)
    return list_student_attendance(db, auth, page, page_size)


@router.get("/admin/overview")
def administrator_attendance_overview(
    department_id: int | None = Query(default=None, gt=0),
    auth: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    ensure_attendance_schema(db)
    return attendance_department_overview(db, auth, department_id)
