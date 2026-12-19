from __future__ import annotations

import secrets
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.auth import api_error
from app.models import (
    Application,
    CampusResource,
    Department,
    ResourceBooking,
    ResourceMaintenance,
    User,
    utc_now,
)
from app.services.audit_service import record_audit_event
from app.services.notification_service import create_notification

KARACHI = ZoneInfo("Asia/Karachi")
UTC = timezone.utc
MAX_BOOKING_DURATION = timedelta(hours=8)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _karachi_datetime(value_date: str, value_time: str) -> datetime:
    try:
        local_date = date.fromisoformat(value_date)
        parsed_time = time.fromisoformat(value_time)
    except ValueError as exc:
        raise api_error(422, "invalid_booking_time", "Use YYYY-MM-DD and HH:MM formats.") from exc
    local = datetime.combine(local_date, parsed_time, tzinfo=KARACHI)
    return local.astimezone(UTC)


def _parse_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise api_error(422, "invalid_maintenance_time", "Maintenance timestamps are invalid.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KARACHI)
    return parsed.astimezone(UTC)


def list_resources(
    db: Session,
    *,
    query: str | None,
    resource_type: str | None,
    department_id: int | None,
    active_only: bool,
    page: int,
    page_size: int,
) -> tuple[list[CampusResource], int]:
    filters: list[Any] = []
    if active_only:
        filters.append(CampusResource.is_active.is_(True))
    if resource_type:
        filters.append(CampusResource.resource_type == resource_type)
    if department_id:
        filters.append(CampusResource.department_id == department_id)
    if query:
        pattern = f"%{query.strip()}%"
        filters.append(
            (CampusResource.name.ilike(pattern))
            | (CampusResource.code.ilike(pattern))
            | (CampusResource.building.ilike(pattern))
        )
    total = db.scalar(select(func.count()).select_from(CampusResource).where(*filters)) or 0
    items = db.scalars(
        select(CampusResource)
        .where(*filters)
        .order_by(CampusResource.name, CampusResource.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return items, int(total)


def list_reviewer_bookings(
    db: Session,
    *,
    department_id: int,
    resource_id: int | None,
    status: str | None,
    booking_date: date | None,
    page: int,
    page_size: int,
) -> tuple[list[ResourceBooking], int]:
    filters: list[Any] = [CampusResource.department_id == department_id]
    if resource_id is not None:
        filters.append(ResourceBooking.resource_id == resource_id)
    if status:
        filters.append(ResourceBooking.status == status)
    if booking_date:
        start = datetime.combine(booking_date, time.min, tzinfo=KARACHI)
        end = datetime.combine(booking_date + timedelta(days=1), time.min, tzinfo=KARACHI)
        filters.append(ResourceBooking.start_at >= start.astimezone(UTC))
        filters.append(ResourceBooking.start_at < end.astimezone(UTC))
    query = (
        select(ResourceBooking)
        .join(CampusResource, CampusResource.id == ResourceBooking.resource_id)
        .where(*filters)
    )
    total = db.scalar(
        select(func.count()).select_from(query.subquery())
    ) or 0
    items = db.scalars(
        query.order_by(ResourceBooking.start_at.desc(), ResourceBooking.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return items, int(total)


def list_maintenance(
    db: Session,
    *,
    resource_id: int | None,
    page: int,
    page_size: int,
) -> tuple[list[tuple[ResourceMaintenance, int]], int]:
    filters: list[Any] = []
    if resource_id is not None:
        filters.append(ResourceMaintenance.resource_id == resource_id)
    total = db.scalar(
        select(func.count()).select_from(ResourceMaintenance).where(*filters)
    ) or 0
    periods = db.scalars(
        select(ResourceMaintenance)
        .where(*filters)
        .order_by(ResourceMaintenance.start_at.desc(), ResourceMaintenance.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    if not periods:
        return [], int(total)
    approved_bookings = db.scalars(
        select(ResourceBooking).where(
            ResourceBooking.status == "approved",
            ResourceBooking.resource_id.in_(
                {period.resource_id for period in periods}
            ),
        )
    ).all()
    rows: list[tuple[ResourceMaintenance, int]] = []
    for period in periods:
        affected = sum(
            1
            for booking in approved_bookings
            if booking.resource_id == period.resource_id
            and _as_utc(booking.start_at) < _as_utc(period.end_at)
            and _as_utc(booking.end_at) > _as_utc(period.start_at)
        )
        rows.append((period, affected))
    return rows, int(total)


def create_resource(db: Session, actor_user_id: int, values: dict[str, Any]) -> CampusResource:
    department = db.get(Department, values["department_id"])
    if department is None or not department.is_active:
        raise api_error(422, "invalid_department", "Department is invalid or inactive.")
    if values["opening_time"] >= values["closing_time"]:
        raise api_error(422, "invalid_operating_hours", "Opening time must be before closing time.")
    if db.scalar(select(CampusResource.id).where(CampusResource.code == values["code"])):
        raise api_error(409, "resource_code_exists", "Resource code already exists.")
    resource = CampusResource(**values)
    try:
        db.add(resource)
        db.flush()
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            event_type="resource_created",
            entity_type="resource",
            entity_id=str(resource.id),
            outcome="success",
            metadata={"resource_code": resource.code, "department_id": resource.department_id},
        )
        db.commit()
        db.refresh(resource)
        return resource
    except IntegrityError as exc:
        db.rollback()
        raise api_error(409, "resource_conflict", "Resource code conflicts with existing data.") from exc
    except Exception:
        db.rollback()
        raise


def update_resource(db: Session, actor_user_id: int, resource_id: int, values: dict[str, Any]) -> CampusResource:
    resource = db.get(CampusResource, resource_id)
    if resource is None:
        raise api_error(404, "resource_not_found", "Resource not found.")
    if "department_id" in values and values["department_id"] is not None:
        department = db.get(Department, values["department_id"])
        if department is None or not department.is_active:
            raise api_error(422, "invalid_department", "Department is invalid or inactive.")
    changed_fields: list[str] = []
    for key, value in values.items():
        if value is None:
            continue
        if getattr(resource, key) != value:
            setattr(resource, key, value)
            changed_fields.append(key)
    opening = resource.opening_time
    closing = resource.closing_time
    if opening >= closing:
        db.rollback()
        raise api_error(422, "invalid_operating_hours", "Opening time must be before closing time.")
    try:
        db.flush()
        if changed_fields:
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                event_type="resource_updated",
                entity_type="resource",
                entity_id=str(resource.id),
                outcome="success",
                metadata={"resource_code": resource.code, "changed_fields": changed_fields},
            )
        db.commit()
        db.refresh(resource)
        return resource
    except Exception:
        db.rollback()
        raise


def get_resource_availability(
    db: Session,
    resource_id: int,
    booking_date: str,
    start_time: str,
    end_time: str,
) -> dict[str, Any]:
    resource = db.get(CampusResource, resource_id)
    if resource is None:
        raise api_error(404, "resource_not_found", "Resource not found.")
    start_at = _karachi_datetime(booking_date, start_time)
    end_at = _karachi_datetime(booking_date, end_time)
    if end_at <= start_at:
        raise api_error(422, "invalid_booking_time", "End time must be later than start time.")
    if utc_now() >= start_at:
        raise api_error(422, "past_booking", "Past or current availability cannot be checked.")
    local_start = start_at.astimezone(KARACHI).time()
    local_end = end_at.astimezone(KARACHI).time()
    if (
        local_start.strftime("%H:%M") < resource.opening_time
        or local_end.strftime("%H:%M") > resource.closing_time
    ):
        raise api_error(422, "outside_operating_hours", "Interval is outside resource operating hours.")
    conflicts = _approved_booking_conflicts(db, resource_id, start_at, end_at)
    maintenance = _maintenance_conflicts(db, resource_id, start_at, end_at)
    return {
        "available": resource.is_active and not resource.is_maintenance and not conflicts and not maintenance,
        "resource_id": resource.id,
        "start_at": start_at.isoformat(),
        "end_at": end_at.isoformat(),
        "confirmed_conflicts": len(conflicts),
        "maintenance_conflicts": len(maintenance),
    }


def _approved_booking_conflicts(db: Session, resource_id: int, start_at: datetime, end_at: datetime):
    return list(db.scalars(
        select(ResourceBooking).where(
            ResourceBooking.resource_id == resource_id,
            ResourceBooking.status == "approved",
            ResourceBooking.start_at < end_at,
            ResourceBooking.end_at > start_at,
        )
    ).all())


def _maintenance_conflicts(db: Session, resource_id: int, start_at: datetime, end_at: datetime):
    return list(db.scalars(
        select(ResourceMaintenance).where(
            ResourceMaintenance.resource_id == resource_id,
            ResourceMaintenance.start_at < end_at,
            ResourceMaintenance.end_at > start_at,
        )
    ).all())


def create_booking(db: Session, user_id: int, values: dict[str, Any]) -> ResourceBooking:
    resource = db.get(CampusResource, values["resource_id"])
    if resource is None:
        raise api_error(404, "resource_not_found", "Resource not found.")
    user = db.get(User, user_id)
    if user is None:
        raise api_error(404, "user_not_found", "User not found.")
    if (
        user.role in {"student", "reviewer"}
        and resource.department_id != user.department_id
    ):
        raise api_error(403, "resource_department_denied", "Resource is outside your department.")
    if not resource.is_active or resource.is_maintenance:
        raise api_error(409, "resource_unavailable", "Resource is inactive or unavailable.")
    start_at = _karachi_datetime(values["booking_date"], values["start_time"])
    end_at = _karachi_datetime(values["booking_date"], values["end_time"])
    if end_at <= start_at:
        raise api_error(422, "invalid_booking_time", "End time must be later than start time.")
    if utc_now() >= start_at:
        raise api_error(422, "past_booking", "Past or current bookings cannot be requested.")
    if end_at - start_at > MAX_BOOKING_DURATION:
        raise api_error(422, "booking_too_long", "Booking duration exceeds the 8-hour limit.")
    if values["attendee_count"] > resource.capacity:
        raise api_error(422, "capacity_exceeded", "Attendee count exceeds resource capacity.")
    local_start = start_at.astimezone(KARACHI).time()
    local_end = end_at.astimezone(KARACHI).time()
    if local_start.strftime("%H:%M") < resource.opening_time or local_end.strftime("%H:%M") > resource.closing_time:
        raise api_error(422, "outside_operating_hours", "Booking is outside resource operating hours.")
    if _approved_booking_conflicts(db, resource.id, start_at, end_at):
        raise api_error(409, "booking_conflict", "Resource is already confirmed for an overlapping time.")
    if _maintenance_conflicts(db, resource.id, start_at, end_at):
        raise api_error(409, "maintenance_conflict", "Maintenance overlaps the requested time.")
    booking = ResourceBooking(
        public_id=secrets.token_hex(16),
        resource_id=resource.id,
        user_id=user_id,
        start_at=start_at,
        end_at=end_at,
        purpose=values["purpose"].strip(),
        attendee_count=values["attendee_count"],
        additional_information=values.get("additional_information"),
        status="requested",
    )
    try:
        db.add(booking)
        db.flush()
        record_audit_event(
            db,
            actor_user_id=user_id,
            event_type="booking_submitted",
            entity_type="resource_booking",
            entity_id=booking.public_id,
            outcome="success",
            metadata={"resource_id": resource.id, "status": "requested"},
        )
        create_notification(
            db,
            recipient_user_id=user_id,
            notification_type="resource_booking_submitted",
            title="Resource booking submitted",
            message=f"Booking request {booking.public_id} was submitted.",
            dedupe_key=f"booking:{booking.id}:submitted",
        )
        db.commit()
        db.refresh(booking)
        return booking
    except Exception:
        db.rollback()
        raise


def decide_booking(db: Session, admin_user_id: int, public_id: str, decision: str, remarks: str | None) -> ResourceBooking:
    if db.get_bind().dialect.name == "sqlite":
        try:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        except OperationalError as exc:
            db.rollback()
            raise api_error(
                409,
                "booking_decision_in_progress",
                "Another booking decision is in progress. Retry shortly.",
            ) from exc
    booking = db.scalar(
        select(ResourceBooking)
        .where(ResourceBooking.public_id == public_id)
        .with_for_update()
    )
    if booking is None:
        raise api_error(404, "booking_not_found", "Booking not found.")
    if booking.status not in {"requested", "under_review", "information_requested"}:
        raise api_error(409, "booking_already_decided", "Booking is no longer pending.")
    if decision == "approve":
        resource = db.scalar(
            select(CampusResource)
            .where(CampusResource.id == booking.resource_id)
            .with_for_update()
        )
        if resource is None or not resource.is_active or resource.is_maintenance:
            raise api_error(
                409,
                "resource_unavailable",
                "The resource is inactive or under maintenance.",
            )
        if booking.attendee_count > resource.capacity:
            raise api_error(
                409,
                "capacity_conflict",
                "Requested attendees exceed the resource's current capacity.",
            )
        conflicts = _approved_booking_conflicts(db, booking.resource_id, booking.start_at, booking.end_at)
        conflicts = [item for item in conflicts if item.id != booking.id]
        maintenance = _maintenance_conflicts(db, booking.resource_id, booking.start_at, booking.end_at)
        if conflicts:
            raise api_error(409, "booking_conflict", "A confirmed booking overlaps this reservation.")
        if maintenance:
            raise api_error(409, "maintenance_conflict", "Maintenance overlaps this reservation.")
        booking.status = "approved"
    else:
        if not remarks:
            db.rollback()
            raise api_error(422, "rejection_reason_required", "A rejection reason is required.")
        booking.status = "rejected"
    booking.decision_remarks = remarks
    booking.updated_at = utc_now()
    try:
        record_audit_event(
            db,
            actor_user_id=admin_user_id,
            event_type="resource_booking_decided",
            entity_type="resource_booking",
            entity_id=booking.public_id,
            outcome="success",
            metadata={"status": booking.status},
        )
        create_notification(
            db,
            recipient_user_id=booking.user_id,
            notification_type=f"resource_booking_{booking.status}",
            title=f"Resource booking {booking.status}",
            message=f"Booking request {booking.public_id} was {booking.status}.",
            dedupe_key=f"booking:{booking.id}:{booking.status}",
        )
        db.commit()
        db.refresh(booking)
        return booking
    except Exception:
        db.rollback()
        raise


def cancel_booking(db: Session, actor_user_id: int, public_id: str) -> ResourceBooking:
    booking = db.scalar(select(ResourceBooking).where(ResourceBooking.public_id == public_id))
    if booking is None:
        raise api_error(404, "booking_not_found", "Booking not found.")
    if booking.user_id != actor_user_id:
        raise api_error(403, "booking_permission_denied", "You cannot cancel another user's booking.")
    if booking.status in {"cancelled", "rejected"}:
        raise api_error(409, "booking_already_closed", "Booking is already closed.")
    booking.status = "cancelled"
    booking.cancelled_at = utc_now()
    booking.updated_at = utc_now()
    try:
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            event_type="resource_booking_cancelled",
            entity_type="resource_booking",
            entity_id=booking.public_id,
            outcome="success",
            metadata={"status": "cancelled"},
        )
        db.commit()
        db.refresh(booking)
        return booking
    except Exception:
        db.rollback()
        raise


def create_maintenance(
    db: Session, actor_user_id: int, values: dict[str, Any]
) -> tuple[ResourceMaintenance, int]:
    resource = db.get(CampusResource, values["resource_id"])
    if resource is None:
        raise api_error(404, "resource_not_found", "Resource not found.")
    start_at = _parse_datetime(values["start_at"])
    end_at = _parse_datetime(values["end_at"])
    if end_at <= start_at:
        raise api_error(422, "invalid_maintenance_time", "Maintenance end must be later than start.")
    affected = list(db.scalars(
        select(ResourceBooking).where(
            ResourceBooking.resource_id == resource.id,
            ResourceBooking.status == "approved",
            ResourceBooking.start_at < end_at,
            ResourceBooking.end_at > start_at,
        )
    ).all())
    period = ResourceMaintenance(
        resource_id=resource.id,
        start_at=start_at,
        end_at=end_at,
        reason=values["reason"].strip(),
        created_by_user_id=actor_user_id,
    )
    try:
        db.add(period)
        db.flush()
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            event_type="resource_maintenance_created",
            entity_type="resource",
            entity_id=str(resource.id),
            outcome="success",
            metadata={"affected_confirmed_bookings": len(affected)},
        )
        for booking in affected:
            create_notification(
                db,
                recipient_user_id=booking.user_id,
                notification_type="resource_maintenance_booking_affected",
                title="Confirmed booking affected by maintenance",
                message=f"Maintenance may affect confirmed booking {booking.public_id}.",
                dedupe_key=f"booking:{booking.id}:maintenance:{period.id}",
            )
        db.commit()
        db.refresh(period)
        return period, len(affected)
    except Exception:
        db.rollback()
        raise
