from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.auth import AuthContext, api_error
from app.models import (
    AttendanceGroup,
    AttendanceMembership,
    AttendanceRecord,
    AttendanceRecordHistory,
    AttendanceSession,
    User,
)
from app.services.audit_service import record_audit_event
from app.services.notification_service import create_notification


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _owned_group(db: Session, group_id: int, auth: AuthContext) -> AttendanceGroup:
    group = db.get(AttendanceGroup, group_id)
    if (
        group is None
        or auth.user.role != "reviewer"
        or group.owner_reviewer_id != auth.user.id
        or group.department_id != auth.user.department_id
    ):
        raise api_error(404, "attendance_group_not_found", "Attendance group not found.")
    return group


def create_attendance_group(
    db: Session,
    auth: AuthContext,
    code: str,
    title: str,
    student_ids: list[int],
) -> AttendanceGroup:
    if auth.user.role != "reviewer" or auth.user.department_id is None:
        raise api_error(403, "forbidden", "You are not allowed to manage attendance.")
    if db.scalar(
        select(AttendanceGroup.id).where(
            AttendanceGroup.department_id == auth.user.department_id,
            AttendanceGroup.code == code,
        )
    ):
        raise api_error(409, "attendance_group_exists", "An attendance group uses that code.")
    group = AttendanceGroup(
        department_id=auth.user.department_id,
        owner_reviewer_id=auth.user.id,
        code=code,
        title=title,
        is_active=True,
    )
    db.add(group)
    db.flush()
    add_attendance_members(db, auth, group.id, student_ids)
    record_audit_event(
        db,
        actor_user_id=auth.user.id,
        event_type="attendance_group_created",
        entity_type="attendance_group",
        entity_id=str(group.id),
        metadata={"department_id": group.department_id, "student_count": len(set(student_ids))},
    )
    db.commit()
    db.refresh(group)
    return group


def add_attendance_members(
    db: Session,
    auth: AuthContext,
    group_id: int,
    student_ids: list[int],
) -> list[AttendanceMembership]:
    group = _owned_group(db, group_id, auth)
    unique_ids = list(dict.fromkeys(student_ids))
    students = list(
        db.scalars(
            select(User).where(
                User.id.in_(unique_ids),
                User.role == "student",
                User.is_active.is_(True),
                User.department_id == group.department_id,
            )
        ).all()
    )
    if len(students) != len(unique_ids):
        raise api_error(
            422,
            "invalid_attendance_students",
            "Every member must be an active student in the group's department.",
        )
    existing = set(
        db.scalars(
            select(AttendanceMembership.student_id).where(
                AttendanceMembership.group_id == group.id
            )
        ).all()
    )
    memberships = []
    for student in students:
        if student.id in existing:
            continue
        membership = AttendanceMembership(group_id=group.id, student_id=student.id)
        db.add(membership)
        memberships.append(membership)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=auth.user.id,
        event_type="attendance_members_added",
        entity_type="attendance_group",
        entity_id=str(group.id),
        metadata={"department_id": group.department_id, "student_count": len(memberships)},
    )
    db.commit()
    return memberships


def list_owned_groups(db: Session, auth: AuthContext) -> list[AttendanceGroup]:
    if auth.user.role != "reviewer":
        raise api_error(403, "forbidden", "You are not allowed to manage attendance.")
    return list(
        db.scalars(
            select(AttendanceGroup)
            .options(joinedload(AttendanceGroup.memberships))
            .where(
                AttendanceGroup.owner_reviewer_id == auth.user.id,
                AttendanceGroup.department_id == auth.user.department_id,
            )
            .order_by(AttendanceGroup.title, AttendanceGroup.id)
        ).unique().all()
    )


def create_attendance_session(
    db: Session,
    auth: AuthContext,
    group_id: int,
    title: str,
    session_date: datetime,
) -> AttendanceSession:
    group = _owned_group(db, group_id, auth)
    if not group.is_active:
        raise api_error(409, "attendance_group_inactive", "The attendance group is inactive.")
    session_date = _utc(session_date)
    attendance_session = AttendanceSession(
        group_id=group.id,
        created_by_reviewer_id=auth.user.id,
        title=title,
        session_date=session_date,
        status="open",
    )
    db.add(attendance_session)
    db.flush()
    memberships = db.scalars(
        select(AttendanceMembership).where(AttendanceMembership.group_id == group.id)
    ).all()
    for membership in memberships:
        record = AttendanceRecord(
            session_id=attendance_session.id,
            student_id=membership.student_id,
            status="present",
            recorded_by_reviewer_id=auth.user.id,
        )
        db.add(record)
        db.flush()
        db.add(
            AttendanceRecordHistory(
                record_id=record.id,
                status="present",
                changed_by_reviewer_id=auth.user.id,
                reason="Initial attendance record",
            )
        )
    record_audit_event(
        db,
        actor_user_id=auth.user.id,
        event_type="attendance_session_created",
        entity_type="attendance_session",
        entity_id=str(attendance_session.id),
        metadata={"group_id": group.id, "department_id": group.department_id},
    )
    db.commit()
    db.refresh(attendance_session)
    return attendance_session


def get_attendance_session(db: Session, auth: AuthContext, session_id: int) -> AttendanceSession:
    attendance_session = db.scalar(
        select(AttendanceSession)
        .options(
            joinedload(AttendanceSession.group),
            joinedload(AttendanceSession.records).joinedload(AttendanceRecord.student),
        )
        .where(AttendanceSession.id == session_id)
    )
    if attendance_session is None:
        raise api_error(404, "attendance_session_not_found", "Attendance session not found.")
    group = attendance_session.group
    if auth.user.role == "reviewer":
        if group.owner_reviewer_id != auth.user.id or group.department_id != auth.user.department_id:
            raise api_error(404, "attendance_session_not_found", "Attendance session not found.")
    else:
        raise api_error(403, "forbidden", "You are not allowed to view attendance sessions.")
    return attendance_session


def save_attendance_records(
    db: Session,
    auth: AuthContext,
    session_id: int,
    records: list[dict[str, Any]],
    reason: str | None,
) -> AttendanceSession:
    attendance_session = get_attendance_session(db, auth, session_id)
    if auth.user.role != "reviewer":
        raise api_error(403, "forbidden", "You are not allowed to edit attendance.")
    if attendance_session.status != "open":
        raise api_error(409, "attendance_session_closed", "Closed attendance cannot be edited.")
    state_update = db.execute(
        update(AttendanceSession)
        .where(
            AttendanceSession.id == attendance_session.id,
            AttendanceSession.status == "open",
        )
        .values(status="open")
    )
    if int(state_update.rowcount or 0) != 1:
        raise api_error(
            409,
            "attendance_session_closed",
            "Closed attendance cannot be edited.",
        )
    member_ids = set(
        db.scalars(
            select(AttendanceMembership.student_id).where(
                AttendanceMembership.group_id == attendance_session.group_id
            )
        ).all()
    )
    record_updates: dict[int, str] = {}
    for item in records:
        if not isinstance(item, dict) or "student_id" not in item or "status" not in item:
            raise api_error(422, "invalid_attendance_record", "Each record requires student_id and status.")
        try:
            student_id = int(item["student_id"])
        except (TypeError, ValueError):
            raise api_error(422, "invalid_attendance_record", "Student id is invalid.")
        status = str(item["status"]).lower()
        if student_id not in member_ids:
            raise api_error(422, "invalid_attendance_student", "Student is not a member of this group.")
        if status not in {"present", "absent", "late"}:
            raise api_error(422, "invalid_attendance_status", "Status must be present, absent, or late.")
        record_updates[student_id] = status
    existing = list(
        db.scalars(
            select(AttendanceRecord).where(AttendanceRecord.session_id == attendance_session.id)
        ).all()
    )
    by_student = {item.student_id: item for item in existing}
    for student_id, status in record_updates.items():
        record = by_student.get(student_id)
        if record is None:
            record = AttendanceRecord(
                session_id=attendance_session.id,
                student_id=student_id,
                status=status,
                recorded_by_reviewer_id=auth.user.id,
            )
            db.add(record)
            db.flush()
        else:
            record.status = status
            record.updated_at = datetime.now(timezone.utc)
        db.add(
            AttendanceRecordHistory(
                record_id=record.id,
                status=status,
                changed_by_reviewer_id=auth.user.id,
                reason=(
                    reason.strip()
                    if reason and reason.strip()
                    else "Explicit attendance save"
                ),
            )
        )
    record_audit_event(
        db,
        actor_user_id=auth.user.id,
        event_type="attendance_records_saved",
        entity_type="attendance_session",
        entity_id=str(attendance_session.id),
        metadata={"group_id": attendance_session.group_id, "record_count": len(record_updates)},
    )
    db.commit()
    db.refresh(attendance_session)
    return attendance_session


def close_attendance_session(db: Session, auth: AuthContext, session_id: int) -> AttendanceSession:
    attendance_session = get_attendance_session(db, auth, session_id)
    if auth.user.role != "reviewer":
        raise api_error(403, "forbidden", "You are not allowed to close attendance.")
    if attendance_session.status == "closed":
        return attendance_session
    member_ids = list(
        db.scalars(
            select(AttendanceMembership.student_id).where(
                AttendanceMembership.group_id == attendance_session.group_id
            )
        ).all()
    )
    unresolved_ids = []
    for student_id in member_ids:
        record = db.scalar(
            select(AttendanceRecord).where(
                AttendanceRecord.session_id == attendance_session.id,
                AttendanceRecord.student_id == student_id,
            )
        )
        if record is None:
            unresolved_ids.append(student_id)
            continue
        explicit_history = db.scalar(
            select(AttendanceRecordHistory.id).where(
                AttendanceRecordHistory.record_id == record.id,
                AttendanceRecordHistory.reason != "Initial attendance record",
            ).limit(1)
        )
        if explicit_history is None:
            unresolved_ids.append(student_id)
    if unresolved_ids:
        raise api_error(
            409,
            "attendance_records_not_saved",
            "Save an explicit Present, Absent, or Late status for every student before closing.",
        )
    state_update = db.execute(
        update(AttendanceSession)
        .where(
            AttendanceSession.id == attendance_session.id,
            AttendanceSession.status == "open",
        )
        .values(status="closed", closed_at=datetime.now(timezone.utc))
    )
    if int(state_update.rowcount or 0) != 1:
        attendance_session = db.get(AttendanceSession, attendance_session.id)
        if attendance_session is not None and attendance_session.status == "closed":
            return attendance_session
        raise api_error(409, "attendance_close_conflict", "Attendance session state changed.")
    attendance_session.status = "closed"
    attendance_session.closed_at = datetime.now(timezone.utc)
    student_ids = list(
        db.scalars(
            select(AttendanceMembership.student_id).where(
                AttendanceMembership.group_id == attendance_session.group_id
            )
        ).all()
    )
    for student_id in student_ids:
        create_notification(
            db,
            recipient_user_id=student_id,
            notification_type="attendance_session_closed",
            title="Attendance session closed",
            message=f"Attendance for {attendance_session.title} has been recorded.",
            internal_link="/attendance",
            dedupe_key=f"attendance:{attendance_session.id}:closed:{student_id}",
        )
    record_audit_event(
        db,
        actor_user_id=auth.user.id,
        event_type="attendance_session_closed",
        entity_type="attendance_session",
        entity_id=str(attendance_session.id),
        metadata={"group_id": attendance_session.group_id},
    )
    db.commit()
    db.refresh(attendance_session)
    return attendance_session


def list_student_attendance(db: Session, auth: AuthContext, page: int = 1, page_size: int = 20) -> dict[str, Any]:
    if auth.user.role != "student":
        raise api_error(403, "forbidden", "Only students can view their own attendance.")
    member_filters = [
        AttendanceMembership.student_id == auth.user.id,
    ]
    base = (
        select(AttendanceRecord)
        .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
        .join(AttendanceMembership, AttendanceMembership.group_id == AttendanceSession.group_id)
        .where(*member_filters, AttendanceRecord.student_id == auth.user.id)
    )
    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    records = list(
        db.scalars(
            base.options(
                joinedload(AttendanceRecord.session).joinedload(AttendanceSession.group)
            )
            .order_by(AttendanceSession.session_date.desc(), AttendanceRecord.id.desc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        ).unique().all()
    )
    all_records = list(
        db.scalars(
            base.options(
                joinedload(AttendanceRecord.session).joinedload(AttendanceSession.group)
            )
        ).unique().all()
    )
    present = sum(1 for item in all_records if item.status in {"present", "late"})
    percentage = round((present / len(all_records) * 100), 2) if all_records else None
    by_group: dict[str, dict[str, int]] = {}
    for item in all_records:
        title = item.session.group.title
        stats = by_group.setdefault(title, {"present": 0, "absent": 0, "late": 0, "total": 0})
        stats[item.status] += 1
        stats["total"] += 1
    return {
        "items": [
            {
                "session_id": item.session_id,
                "title": item.session.title,
                "group_title": item.session.group.title,
                "session_date": item.session.session_date.isoformat(),
                "status": item.status,
            }
            for item in records
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "attendance_percentage": percentage,
        "group_summaries": by_group,
    }


def list_owned_sessions(
    db: Session,
    auth: AuthContext,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    if auth.user.role != "reviewer":
        raise api_error(403, "forbidden", "You are not allowed to view faculty attendance.")
    base = (
        select(AttendanceSession)
        .join(AttendanceGroup, AttendanceGroup.id == AttendanceSession.group_id)
        .where(
            AttendanceGroup.owner_reviewer_id == auth.user.id,
            AttendanceGroup.department_id == auth.user.department_id,
        )
    )
    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    sessions = list(
        db.scalars(
            base.options(joinedload(AttendanceSession.group))
            .order_by(AttendanceSession.session_date.desc(), AttendanceSession.id.desc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        ).unique().all()
    )
    return {
        "items": [
            {
                "id": item.id,
                "title": item.title,
                "session_date": item.session_date.isoformat(),
                "status": item.status,
                "group": {"id": item.group_id, "code": item.group.code, "title": item.group.title},
            }
            for item in sessions
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def get_session_records(db: Session, auth: AuthContext, session_id: int) -> dict[str, Any]:
    attendance_session = get_attendance_session(db, auth, session_id)
    records = list(
        db.scalars(
            select(AttendanceRecord)
            .options(joinedload(AttendanceRecord.student))
            .where(AttendanceRecord.session_id == session_id)
            .order_by(AttendanceRecord.student_id)
        ).all()
    )
    return {
        "session": {
            "id": attendance_session.id,
            "title": attendance_session.title,
            "session_date": attendance_session.session_date.isoformat(),
            "status": attendance_session.status,
            "group": {
                "id": attendance_session.group_id,
                "code": attendance_session.group.code,
                "title": attendance_session.group.title,
            },
        },
        "items": [
            {
                "student_id": item.student_id,
                "student_name": item.student.full_name,
                "student_number": item.student.student_number,
                "status": item.status,
                "recorded_at": item.recorded_at.isoformat(),
                "updated_at": item.updated_at.isoformat(),
            }
            for item in records
        ],
    }


def attendance_department_overview(
    db: Session,
    auth: AuthContext,
    department_id: int | None,
) -> dict[str, Any]:
    if auth.user.role != "administrator":
        raise api_error(403, "forbidden", "You are not allowed to view attendance summaries.")
    filters = []
    if department_id is not None:
        filters.append(AttendanceGroup.department_id == department_id)
    groups = list(
        db.scalars(
            select(AttendanceGroup)
            .where(*filters)
            .order_by(AttendanceGroup.department_id, AttendanceGroup.title)
        ).all()
    )
    items = []
    for group in groups:
        session_count = int(
            db.scalar(select(func.count(AttendanceSession.id)).where(AttendanceSession.group_id == group.id)) or 0
        )
        record_rows = db.execute(
            select(AttendanceRecord.status, func.count(AttendanceRecord.id))
            .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
            .where(AttendanceSession.group_id == group.id)
            .group_by(AttendanceRecord.status)
        ).all()
        counts = {status: int(count) for status, count in record_rows}
        total = sum(counts.values())
        present = counts.get("present", 0) + counts.get("late", 0)
        items.append(
            {
                "group_id": group.id,
                "code": group.code,
                "title": group.title,
                "department_id": group.department_id,
                "session_count": session_count,
                "record_count": total,
                "attendance_percentage": round(present / total * 100, 2) if total else None,
                "counts": {
                    "present": counts.get("present", 0),
                    "absent": counts.get("absent", 0),
                    "late": counts.get("late", 0),
                },
            }
        )
    return {"items": items, "department_id": department_id}
